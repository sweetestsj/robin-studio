"""Text-free mock photo downloader and local-folder Vault seeder.

Reuses the M1 `VaultSyncWorker` pipeline (burst dedup, 1600px downscale, tagging,
768-dim pgvector embeddings, S3 upload) so prototyping with a local text-free photo
library exercises the exact same ingestion path as Google Drive / Google Photos.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import mimetypes
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.config import get_settings

from .clients import (
    GeminiVisionEmbedder,
    PostgresVaultRepository,
    S3VaultStorage,
)
from .models import DriveFile, VisionResult
from .sync import VaultSyncWorker

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

# 10 clean, text-free photography themes with Korean + English semantic tags & moods
SEED_THEMES: tuple[tuple[str, list[str], str], ...] = (
    ("park", ["로빈", "공원", "산책", "놀이터", "park", "outdoor", "walk"], "신남"),
    ("beach", ["로빈", "바다", "해변", "여름", "여행", "beach", "ocean", "summer"], "행복"),
    ("garden", ["로빈", "꽃", "정원", "봄", "garden", "flower", "spring"], "평온"),
    ("picnic", ["로빈", "소풍", "나들이", "잔디", "picnic", "sunny", "grass"], "행복"),
    ("sunset", ["로빈", "노을", "저녁", "하늘", "sunset", "evening", "warm"], "포근"),
    ("bakery", ["로빈", "간식", "빵", "딸기", "케이크", "snack", "bakery", "food"], "행복"),
    ("morning", ["로빈", "아침", "햇살", "집", "morning", "cozy", "home"], "포근"),
    ("forest", ["로빈", "숲", "자연", "나무", "forest", "nature", "trees"], "평온"),
    ("pets", ["로빈", "강아지", "동물", "친구", "dog", "pet", "cute"], "장난"),
    ("travel", ["로빈", "여행", "추억", "주말", "travel", "weekend", "family"], "신남"),
)


class LocalFolderDriveClient:
    """Adapter implementing `DriveClient` over a local directory of photos.

    Leaves source files untouched by default (`delete_after_ingest=False`) so
    mock libraries or Google Photos exports can be safely re-tested.
    """

    def __init__(self, root_dir: str | Path, *, delete_after_ingest: bool = False) -> None:
        self._root = Path(root_dir)
        self._delete_after_ingest = delete_after_ingest
        self._paths_by_id: dict[str, Path] = {}

    def _file_id_for(self, path: Path) -> str:
        rel = str(path.relative_to(self._root)).replace("\\", "/")
        digest = hashlib.sha256(rel.encode("utf-8")).hexdigest()[:16]
        return f"local_{digest}"

    def list_inbox_files(self, folder_id: str) -> list[DriveFile]:
        self._paths_by_id.clear()
        files: list[DriveFile] = []
        if not self._root.is_dir():
            return files

        for path in sorted(self._root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            mime, _ = mimetypes.guess_type(path.name)
            mime = mime or "image/jpeg"
            stat = path.stat()
            mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
            fid = self._file_id_for(path)
            self._paths_by_id[fid] = path
            files.append(
                DriveFile(
                    id=fid,
                    name=path.name,
                    mime_type=mime,
                    created_time=mtime,
                    modified_time=mtime,
                    size=stat.st_size,
                )
            )
        return files

    def download_photo(self, file_id: str) -> bytes:
        return self._paths_by_id[file_id].read_bytes()

    def get_file_metadata(self, file_id: str) -> DriveFile:
        path = self._paths_by_id[file_id]
        stat = path.stat()
        mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
        mime, _ = mimetypes.guess_type(path.name)
        return DriveFile(
            id=file_id,
            name=path.name,
            mime_type=mime or "image/jpeg",
            created_time=mtime,
            modified_time=mtime,
            size=stat.st_size,
        )

    def fetch_video_thumbnail(self, thumbnail_link: str, size: int = 1200) -> bytes:
        raise NotImplementedError("LocalFolderDriveClient only ingests image files")

    def trash_file(self, file_id: str) -> None:
        if self._delete_after_ingest and file_id in self._paths_by_id:
            self._paths_by_id[file_id].unlink(missing_ok=True)


class LocalStubVisionEmbedder:
    """Zero-cost offline Vision & 768-dim embedding generator for prototype seeding.

    Derives Korean + English tags from theme-named filenames (e.g. `beach_001.jpg`)
    and computes a normalized 768-dim hashed character-trigram vector so pgvector
    cosine search retrieves thematically matching photos without any API key.
    """

    DIM = 768

    @staticmethod
    def _match_theme(filename: str) -> tuple[list[str], str]:
        lowered = filename.lower()
        for theme, tags, mood in SEED_THEMES:
            if theme in lowered:
                return list(tags), mood
        return ["로빈", "일상", "추억", "robin", "daily", "family"], "행복"

    def analyze_image(self, image_bytes: bytes, mime_type: str = "image/jpeg") -> VisionResult:
        # Filename-specific tags are enriched in embed_asset; base vision returns open eyes + center bbox
        return VisionResult(
            tags=["로빈", "가족", "robin", "family"],
            mood="행복",
            age_label="2살",
            face_bbox={"x": 0.3, "y": 0.22, "w": 0.4, "h": 0.4},
            eyes_open_score=0.95,
        )

    @classmethod
    def embed_text(cls, text: str) -> list[float]:
        vec = [0.0] * cls.DIM
        cleaned = f" {text.lower().strip()} "
        tokens = [t for t in cleaned.replace(",", " ").split() if t]
        for tok in tokens:
            padded = f"^{tok}$"
            ngrams = [padded[i : i + 3] for i in range(max(1, len(padded) - 2))]
            for ng in ngrams:
                h = int(hashlib.blake2b(ng.encode("utf-8"), digest_size=4).hexdigest(), 16)
                idx = h % cls.DIM
                sign = 1.0 if (h & 1) == 0 else -1.0
                vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            vec[0] = 1.0
            return vec
        return [v / norm for v in vec]

    def embed_asset(self, vision: VisionResult, filename: str = "") -> list[float]:
        theme_tags, theme_mood = self._match_theme(filename)
        merged_tags = list(dict.fromkeys([*theme_tags, *vision.tags]))
        # Mutate vision.tags in place if possible or include in embedding text
        vision.tags[:] = merged_tags
        summary = " ".join([*merged_tags, theme_mood, filename])
        return self.embed_text(summary)


def download_text_free_cc0_photos(
    dest_dir: str | Path,
    *,
    count: int = 100,
    width: int = 1600,
    height: int = 1200,
    timeout: float = 20.0,
) -> list[Path]:
    """Download `count` text-free high-res CC0/Unsplash photos via Picsum deterministic seeds."""
    out_dir = Path(dest_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []

    with httpx.Client(follow_redirects=True, timeout=timeout) as client:
        for idx in range(1, count + 1):
            theme = SEED_THEMES[(idx - 1) % len(SEED_THEMES)][0]
            target = out_dir / f"{theme}_{idx:03d}.jpg"
            if target.exists() and target.stat().st_size > 1024:
                saved.append(target)
                continue
            url = f"https://picsum.photos/seed/robin-{theme}-{idx}/{width}/{height}"
            resp = client.get(url)
            resp.raise_for_status()
            target.write_bytes(resp.content)
            saved.append(target)
    return saved


def ingest_local_folder(
    source_dir: str | Path,
    *,
    use_gemini: bool = False,
) -> dict:
    """Ingest a local photo folder into MinIO + Postgres using the M1 VaultSyncWorker."""
    settings = get_settings()
    drive = LocalFolderDriveClient(source_dir, delete_after_ingest=False)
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
        inbox_folder_id=str(source_dir),
        max_image_dim=settings.worker_max_image_dim,
        burst_window_seconds=settings.worker_burst_window_seconds,
    )
    return worker.run_once().to_dict()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Robin Studio text-free mock photo seeder")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_dl = sub.add_parser("download", help="Download N text-free high-res photos locally")
    p_dl.add_argument("--count", type=int, default=100, help="Number of photos (default: 100)")
    p_dl.add_argument("--dir", default="data/seed_photos", help="Destination folder")

    p_ing = sub.add_parser("ingest", help="Ingest a local photo folder into MinIO + Postgres")
    p_ing.add_argument("--dir", default="data/seed_photos", help="Source photo folder")
    p_ing.add_argument(
        "--use-gemini",
        action="store_true",
        help="Use live Gemini Vision & embeddings instead of the $0 offline stub",
    )

    args = parser.parse_args(argv)
    if args.cmd == "download":
        files = download_text_free_cc0_photos(args.dir, count=args.count)
        print(json.dumps({"downloaded": len(files), "dir": str(Path(args.dir).resolve())}))
        return 0
    if args.cmd == "ingest":
        report = ingest_local_folder(args.dir, use_gemini=args.use_gemini)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if not report.get("errors") else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
