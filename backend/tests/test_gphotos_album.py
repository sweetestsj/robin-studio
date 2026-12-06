"""Hermetic tests for Google Photos shared-album parser, timeline sampler, and importer."""
from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from PIL import Image, ImageDraw

from worker.gphotos_album import (
    SharedAlbumDriveClient,
    parse_shared_album_html,
    sample_across_timeline,
)
from worker.seed import LocalStubVisionEmbedder
from worker.sync import VaultSyncWorker


def _make_jpeg(seed: int) -> bytes:
    img = Image.new("RGB", (600, 450), ((seed * 53) % 255, (seed * 97) % 255, 190))
    draw = ImageDraw.Draw(img)
    draw.ellipse([seed * 15, 40, seed * 15 + 180, 260], fill=(255, 235, 210))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _mock_album_html() -> str:
    base_ms = int(datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
    day_ms = 86_400 * 1000
    entries = [
        [
            "id_photo_1",
            ["https://lh3.googleusercontent.com/pw/AAA111", 4032, 3024],
            base_ms,
        ],
        [
            "id_photo_2",
            ["https://lh3.googleusercontent.com/pw/BBB222", 3024, 4032],
            base_ms + 30 * day_ms,
        ],
        [
            "id_video_3",
            ["https://lh3.googleusercontent.com/pw/CCC333", 1920, 1080],
            base_ms + 60 * day_ms,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            {"76647426": [12500]},  # Video metadata marker
        ],
    ]
    payload = json.dumps(["album_meta", entries])
    return f"<html><script>AF_initDataCallback({{key: 'ds:1', hash: '1', data:{payload}, sideChannel: {{}}}});</script></html>"


class _FakeStorage:
    def __init__(self) -> None:
        self.objects = {}

    def put_object(self, key: str, data: bytes, content_type: str) -> str:
        self.objects[key] = (data, content_type)
        return key


class _FakeRepo:
    def __init__(self) -> None:
        self.assets = {}
        self.ignored = {}

    def is_hash_ignored(self, phash: str) -> bool:
        return phash in self.ignored

    def has_drive_file(self, drive_file_id: str) -> bool:
        return drive_file_id in self.assets

    def save_asset(self, asset) -> int:
        self.assets[asset.drive_file_id] = asset
        return len(self.assets)

    def record_ignored_hash(self, phash: str, drive_file_id: str, reason: str) -> None:
        self.ignored[phash] = (drive_file_id, reason)


def test_parse_shared_album_html_extracts_photos_and_video_flags():
    items = parse_shared_album_html(_mock_album_html())
    assert len(items) == 3
    assert items[0].item_id == "gp_id_photo_1"
    assert items[0].is_video is False
    assert items[0].base_url == "https://lh3.googleusercontent.com/pw/AAA111"
    assert items[2].item_id == "gp_id_video_3"
    assert items[2].is_video is True


def test_sample_across_timeline_distributes_evenly():
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    # 100 photos across 100 days -> sample 10 evenly
    items = [(i, start + timedelta(days=i)) for i in range(100)]
    sampled = sample_across_timeline(items, timestamp_fn=lambda x: x[1], target_count=10)
    assert len(sampled) == 10
    # Verify span covers near start and near end
    days = [x[0] for x in sampled]
    assert days[0] <= 10
    assert days[-1] >= 90
    assert days == sorted(days)


def test_shared_album_client_integrates_with_m1_worker():
    html_resp = MagicMock()
    html_resp.text = _mock_album_html()

    photo1_resp = MagicMock()
    photo1_resp.content = _make_jpeg(1)
    photo2_resp = MagicMock()
    photo2_resp.content = _make_jpeg(5)
    video_thumb_resp = MagicMock()
    video_thumb_resp.content = _make_jpeg(9)

    requested_urls: list[str] = []

    def fake_get(url: str, **kwargs):
        requested_urls.append(url)
        if "photos.google.com" in url:
            return html_resp
        if "AAA111=w1600" in url:
            return photo1_resp
        if "BBB222=w1600" in url:
            return photo2_resp
        if "CCC333=s1200" in url:
            return video_thumb_resp
        raise AssertionError(f"Unexpected URL: {url}")

    drive = SharedAlbumDriveClient("https://photos.google.com/share/fake", sample_count=500)
    storage = _FakeStorage()
    repo = _FakeRepo()

    with patch("worker.gphotos_album.httpx.get", side_effect=fake_get):
        worker = VaultSyncWorker(
            drive=drive,
            vision=LocalStubVisionEmbedder(),
            storage=storage,
            repo=repo,
            inbox_folder_id="shared-album",
            sleep_fn=lambda _: None,
        )
        report = worker.run_once()

    assert report.errors == []
    assert report.winners_stored == 2
    assert report.videos_indexed == 1
    assert repo.assets["gp_id_video_3"].source_type == "video_thumbnail"
    assert any("AAA111=w1600" in u for u in requested_urls)
    assert any("CCC333=s1200" in u for u in requested_urls)
