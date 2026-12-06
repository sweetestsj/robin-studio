"""Google Photos shared-album importer with timeline-stratified sampling.

Fetches photo metadata from a link-shared Google Photos album URL
(`https://photos.google.com/share/...`), samples up to `sample_count` items evenly
across the album's timeline, and feeds them through the M1 `VaultSyncWorker`
pipeline (requesting `=w1600` for photos and `=s1200` stills for videos — never
downloading video files).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TypeVar

import httpx

from app.config import get_settings

from .clients import (
    GeminiVisionEmbedder,
    PostgresVaultRepository,
    S3VaultStorage,
    rewrite_thumbnail_url,
)
from .models import DriveFile
from .seed import LocalStubVisionEmbedder
from .sync import VaultSyncWorker

logger = logging.getLogger(__name__)

T = TypeVar("T")

_AF_CALLBACK_RE = re.compile(
    r"AF_initDataCallback\(\s*\{[^}]*key\s*:\s*['\"]ds:1['\"][^}]*data\s*:\s*(\[.*?\])\s*,\s*sideChannel",
    re.DOTALL,
)
_LH3_URL_RE = re.compile(r"https://lh3\.googleusercontent\.com/pw/[A-Za-z0-9_\-]+")


@dataclass(frozen=True)
class SharedAlbumItem:
    """Single photo or video item extracted from a Google Photos shared album."""

    item_id: str
    base_url: str
    taken_at: datetime
    width: int | None = None
    height: int | None = None
    is_video: bool = False


def sample_across_timeline(
    items: list[T],
    *,
    timestamp_fn: Callable[[T], datetime],
    target_count: int = 500,
) -> list[T]:
    """Select up to `target_count` items distributed evenly across the full timeline.

    Items are sorted chronologically; when `len(items) > target_count`, the timeline
    is divided into `target_count` evenly spaced strata (falling back to even index
    spacing when timestamps are identical) and 1 representative is picked per stratum.
    """
    if target_count <= 0 or not items:
        return []
    ordered = sorted(items, key=timestamp_fn)
    if len(ordered) <= target_count:
        return ordered

    t_min = timestamp_fn(ordered[0]).timestamp()
    t_max = timestamp_fn(ordered[-1]).timestamp()
    span = t_max - t_min

    # If all timestamps collapse to the same instant, sample evenly by index
    if span <= 1.0:
        step = (len(ordered) - 1) / max(1, target_count - 1)
        return [ordered[round(i * step)] for i in range(target_count)]

    # Bucket items into `target_count` time strata; pick the item closest to each stratum's midpoint
    chosen_indices: set[int] = set()
    selected: list[T] = []
    buckets: list[list[int]] = [[] for _ in range(target_count)]

    for idx, item in enumerate(ordered):
        ts = timestamp_fn(item).timestamp()
        b = int(((ts - t_min) / span) * target_count)
        b = min(target_count - 1, max(0, b))
        buckets[b].append(idx)

    for b_idx, member_indices in enumerate(buckets):
        if not member_indices:
            continue
        mid_ts = t_min + ((b_idx + 0.5) / target_count) * span
        best_idx = min(
            member_indices,
            key=lambda i: abs(timestamp_fn(ordered[i]).timestamp() - mid_ts),
        )
        chosen_indices.add(best_idx)
        selected.append(ordered[best_idx])

    # Top up from remaining items (evenly spaced) if sparse time gaps left fewer than target_count
    if len(selected) < target_count:
        remaining = [i for i in range(len(ordered)) if i not in chosen_indices]
        needed = target_count - len(selected)
        if len(remaining) <= needed:
            extra_indices = remaining
        else:
            step = (len(remaining) - 1) / max(1, needed - 1)
            extra_indices = [remaining[round(k * step)] for k in range(needed)]
        for i in extra_indices:
            chosen_indices.add(i)
            selected.append(ordered[i])

    selected.sort(key=timestamp_fn)
    return selected[:target_count]


def _extract_timestamp_ms(entry: list) -> datetime:
    # Google Photos ds:1 entries typically store capture epoch ms at index 2 (or 5)
    for idx in (2, 5):
        if len(entry) > idx and isinstance(entry[idx], (int, float)) and entry[idx] > 1_000_000_000_000:
            return datetime.fromtimestamp(entry[idx] / 1000.0, tz=timezone.utc)
    return datetime.now(timezone.utc)


def _is_video_entry(entry: list) -> bool:
    # Video entries in Google Photos ds:1 carry a nested metadata dict/list around index 15
    if len(entry) > 15 and isinstance(entry[15], dict) and entry[15]:
        return True
    if len(entry) > 15 and isinstance(entry[15], list) and any(
        isinstance(x, dict) and x for x in entry[15]
    ):
        return True
    return False


def parse_shared_album_html(html: str) -> list[SharedAlbumItem]:
    """Parse photo & video items from a Google Photos shared album HTML page."""
    items: list[SharedAlbumItem] = []
    seen_urls: set[str] = set()

    match = _AF_CALLBACK_RE.search(html)
    if match:
        try:
            payload = json.loads(match.group(1))
            raw_entries = payload[1] if isinstance(payload, list) and len(payload) > 1 else []
            if isinstance(raw_entries, list):
                for entry in raw_entries:
                    if not isinstance(entry, list) or len(entry) < 2:
                        continue
                    media = entry[1]
                    if not isinstance(media, list) or not media or not isinstance(media[0], str):
                        continue
                    base_url = media[0].split("=")[0]
                    if not base_url.startswith("https://lh3.googleusercontent.com/"):
                        continue
                    if base_url in seen_urls:
                        continue
                    seen_urls.add(base_url)

                    raw_id = str(entry[0]) if entry[0] else hashlib.sha256(base_url.encode()).hexdigest()[:16]
                    w = int(media[1]) if len(media) > 1 and isinstance(media[1], (int, float)) else None
                    h = int(media[2]) if len(media) > 2 and isinstance(media[2], (int, float)) else None
                    items.append(
                        SharedAlbumItem(
                            item_id=f"gp_{raw_id}",
                            base_url=base_url,
                            taken_at=_extract_timestamp_ms(entry),
                            width=w,
                            height=h,
                            is_video=_is_video_entry(entry),
                        )
                    )
        except Exception as exc:
            logger.warning("Structured ds:1 parse failed, falling back to URL scan: %s", exc)

    if items:
        return items

    # Resilient fallback: scan for lh3.googleusercontent.com/pw/... URLs in the HTML
    now = datetime.now(timezone.utc)
    for idx, url in enumerate(_LH3_URL_RE.findall(html)):
        base_url = url.split("=")[0]
        if base_url in seen_urls:
            continue
        seen_urls.add(base_url)
        digest = hashlib.sha256(base_url.encode()).hexdigest()[:16]
        items.append(
            SharedAlbumItem(
                item_id=f"gp_{digest}",
                base_url=base_url,
                taken_at=datetime.fromtimestamp(now.timestamp() + idx, tz=timezone.utc),
            )
        )
    return items


class SharedAlbumDriveClient:
    """`DriveClient` adapter backed by a Google Photos shared album URL.

    - Requests `=w1600` directly for photos (fast, low bandwidth).
    - Exposes videos with `thumbnail_link=f"{base_url}=s1200"` so M1 NEVER downloads videos.
    - `trash_file` is a safe no-op (never modifies your Google Photos album).
    """

    def __init__(
        self,
        album_url: str,
        *,
        sample_count: int = 500,
        max_dim: int = 1600,
        timeout: float = 30.0,
    ) -> None:
        self._album_url = album_url
        self._sample_count = sample_count
        self._max_dim = max_dim
        self._timeout = timeout
        self._items_by_id: dict[str, SharedAlbumItem] = {}

    def list_inbox_files(self, folder_id: str) -> list[DriveFile]:
        resp = httpx.get(
            self._album_url,
            follow_redirects=True,
            timeout=self._timeout,
            headers={"User-Agent": "Mozilla/5.0 (compatible; RobinStudio/1.0)"},
        )
        resp.raise_for_status()
        parsed = parse_shared_album_html(resp.text)
        sampled = sample_across_timeline(
            parsed,
            timestamp_fn=lambda it: it.taken_at,
            target_count=self._sample_count,
        )
        logger.info(
            "Shared album parsed %d items; sampled %d across timeline",
            len(parsed),
            len(sampled),
        )

        self._items_by_id.clear()
        files: list[DriveFile] = []
        for it in sampled:
            self._items_by_id[it.item_id] = it
            if it.is_video:
                files.append(
                    DriveFile(
                        id=it.item_id,
                        name=f"{it.item_id}.mp4",
                        mime_type="video/mp4",
                        created_time=it.taken_at,
                        thumbnail_link=f"{it.base_url}=s1200",
                    )
                )
            else:
                files.append(
                    DriveFile(
                        id=it.item_id,
                        name=f"{it.item_id}.jpg",
                        mime_type="image/jpeg",
                        created_time=it.taken_at,
                    )
                )
        return files

    def download_photo(self, file_id: str) -> bytes:
        item = self._items_by_id[file_id]
        if item.is_video:
            raise AssertionError("Videos must never be downloaded; use fetch_video_thumbnail")
        url = f"{item.base_url}=w{self._max_dim}"
        resp = httpx.get(url, follow_redirects=True, timeout=self._timeout)
        resp.raise_for_status()
        return resp.content

    def get_file_metadata(self, file_id: str) -> DriveFile:
        it = self._items_by_id[file_id]
        return DriveFile(
            id=it.item_id,
            name=f"{it.item_id}.mp4" if it.is_video else f"{it.item_id}.jpg",
            mime_type="video/mp4" if it.is_video else "image/jpeg",
            created_time=it.taken_at,
            thumbnail_link=f"{it.base_url}=s1200" if it.is_video else None,
        )

    def fetch_video_thumbnail(self, thumbnail_link: str, size: int = 1200) -> bytes:
        url = rewrite_thumbnail_url(thumbnail_link, size=size)
        resp = httpx.get(url, follow_redirects=True, timeout=self._timeout)
        resp.raise_for_status()
        return resp.content

    def trash_file(self, file_id: str) -> None:
        # Never modify or delete items from a shared Google Photos album
        return None


def ingest_shared_album(
    album_url: str,
    *,
    sample_count: int = 500,
    use_gemini: bool = False,
) -> dict:
    """Ingest up to `sample_count` timeline-sampled items from a Google Photos shared album."""
    settings = get_settings()
    drive = SharedAlbumDriveClient(
        album_url,
        sample_count=sample_count,
        max_dim=settings.worker_max_image_dim,
    )
    if use_gemini:
        if not settings.gemini_api_key:
            raise ValueError("ROBIN_GEMINI_API_KEY is required when --use-gemini is set")
        vision = GeminiVisionEmbedder(
            api_key=settings.gemini_api_key,
            vision_model=settings.gemini_vision_model,
            embedding_model=settings.gemini_embedding_model,
        )
    else:
        vision = LocalStubVisionEmbedder()

    storage = S3VaultStorage(
        endpoint_url=settings.s3_endpoint_url,
        access_key=settings.s3_access_key,
        secret_key=settings.s3_secret_key,
        bucket=settings.s3_bucket,
    )
    repo = PostgresVaultRepository(settings.database_url)
    worker = VaultSyncWorker(
        drive=drive,
        vision=vision,
        storage=storage,
        repo=repo,
        inbox_folder_id="shared-album",
        max_image_dim=settings.worker_max_image_dim,
        burst_window_seconds=settings.worker_burst_window_seconds,
    )
    return worker.run_once().to_dict()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(
        description="Import timeline-sampled photos from a Google Photos shared album URL"
    )
    parser.add_argument("--url", required=True, help="Google Photos shared album URL")
    parser.add_argument(
        "--sample",
        type=int,
        default=500,
        help="Max photos sampled evenly across the timeline (default: 500)",
    )
    parser.add_argument(
        "--use-gemini",
        action="store_true",
        help="Use live Gemini Vision tagging + embeddings instead of the $0 offline stub",
    )
    args = parser.parse_args(argv)
    report = ingest_shared_album(args.url, sample_count=args.sample, use_gemini=args.use_gemini)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not report.get("errors") else 1


if __name__ == "__main__":
    raise SystemExit(main())
