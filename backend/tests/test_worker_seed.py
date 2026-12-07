"""Hermetic tests for the text-free mock photo downloader and local-folder Vault seeder."""
from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image, ImageDraw

from worker.clustering import cosine_similarity
from worker.seed import (
    LocalFolderDriveClient,
    LocalStubVisionEmbedder,
    download_text_free_cc0_photos,
)
from worker.sync import VaultSyncWorker


def _make_distinct_jpeg(idx: int) -> bytes:
    img = Image.new("RGB", (800, 600), ((idx * 67) % 255, (idx * 113) % 255, 180))
    draw = ImageDraw.Draw(img)
    draw.rectangle([idx * 30, 50, idx * 30 + 220, 450], fill=(255, 240, 210))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


class _FakeStorage:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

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


def test_local_folder_seeder_ingests_through_m1_worker_without_deleting_files(tmp_path: Path):
    p1 = tmp_path / "beach_001.jpg"
    p2 = tmp_path / "park_002.jpg"
    p1.write_bytes(_make_distinct_jpeg(1))
    p2.write_bytes(_make_distinct_jpeg(5))

    drive = LocalFolderDriveClient(tmp_path, delete_after_ingest=False)
    vision = LocalStubVisionEmbedder()
    storage = _FakeStorage()
    repo = _FakeRepo()

    worker = VaultSyncWorker(
        drive=drive,
        vision=vision,
        storage=storage,
        repo=repo,
        inbox_folder_id=str(tmp_path),
        sleep_fn=lambda _: None,
    )
    report = worker.run_once()

    assert report.errors == []
    assert report.photos_scanned == 2
    assert report.winners_stored == 2
    # Source files must NOT be deleted when delete_after_ingest=False
    assert p1.exists() and p2.exists()
    assert len(storage.objects) == 2

    all_tags = {tag for a in repo.assets.values() for tag in a.tags}
    assert "바다" in all_tags and "공원" in all_tags
    for asset in repo.assets.values():
        assert len(asset.embedding) == 768


def test_local_stub_embedder_semantic_similarity():
    v_beach = LocalStubVisionEmbedder.embed_text("로빈 바다 해변 여름")
    v_beach_query = LocalStubVisionEmbedder.embed_text("바다 여행 여름")
    v_bakery = LocalStubVisionEmbedder.embed_text("빵 케이크 딸기 간식")

    assert len(v_beach) == 768
    assert cosine_similarity(v_beach, v_beach_query) > cosine_similarity(v_beach, v_bakery)


def test_download_text_free_cc0_photos_mocked_http(tmp_path: Path):
    fake_bytes = _make_distinct_jpeg(2)
    mock_resp = MagicMock()
    mock_resp.content = fake_bytes
    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.get.return_value = mock_resp

    with patch("worker.seed.httpx.Client", return_value=mock_client):
        paths = download_text_free_cc0_photos(tmp_path, count=4)

    assert len(paths) == 4
    assert [p.name for p in paths] == [
        "park_001.jpg",
        "beach_002.jpg",
        "garden_003.jpg",
        "picnic_004.jpg",
    ]
    assert all(p.read_bytes() == fake_bytes for p in paths)


def test_takeout_json_sidecar_and_stratified_sampling(tmp_path: Path):
    import json
    from datetime import datetime, timezone

    base_ts = int(datetime(2024, 1, 1, tzinfo=timezone.utc).timestamp())
    for i in range(10):
        jpg = tmp_path / f"IMG_{i:03d}.jpg"
        jpg.write_bytes(_make_distinct_jpeg(i + 1))
        sidecar = tmp_path / f"IMG_{i:03d}.jpg.supplemental-metadata.json"
        sidecar.write_text(json.dumps({"photoTakenTime": {"timestamp": str(base_ts + i * 86400)}}))

    drive = LocalFolderDriveClient(tmp_path, sample_count=4)
    sampled = drive.list_inbox_files(str(tmp_path))
    assert len(sampled) == 4
    assert sampled[0].created_time.year == 2024
    assert sampled == sorted(sampled, key=lambda f: f.created_time)

