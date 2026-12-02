"""Hermetic end-to-end tests for VaultSyncWorker and Gemini/Drive helpers."""
from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from PIL import Image, ImageDraw, ImageFilter

from worker.clients import GeminiVisionEmbedder, PostgresVaultRepository, rewrite_thumbnail_url
from worker.models import DriveFile, VaultAssetRecord, VisionResult
from worker.sync import VaultSyncWorker


def _make_jpeg(size: tuple[int, int], *, color: tuple[int, int, int], blur: float = 0.0) -> bytes:
    img = Image.new("RGB", size, (245, 245, 245))
    draw = ImageDraw.Draw(img)
    for y in range(0, size[1], 32):
        for x in range(0, size[0], 32):
            if ((x // 32) + (y // 32)) % 2 == 0:
                draw.rectangle([x, y, x + 31, y + 31], fill=color)
    if blur > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


class FakeDriveClient:
    def __init__(
        self,
        files: list[DriveFile],
        photo_bytes: dict[str, bytes],
        thumb_bytes: dict[str, bytes] | None = None,
        metadata_sequence: dict[str, list[DriveFile]] | None = None,
    ) -> None:
        self._files = files
        self._photo_bytes = photo_bytes
        self._thumb_bytes = thumb_bytes or {}
        self._metadata_sequence = {k: list(v) for k, v in (metadata_sequence or {}).items()}
        self.downloaded_photo_ids: list[str] = []
        self.fetched_thumb_urls: list[str] = []
        self.trashed_ids: list[str] = []

    def list_inbox_files(self, folder_id: str) -> list[DriveFile]:
        return list(self._files)

    def download_photo(self, file_id: str) -> bytes:
        # Guardrail: video files must NEVER be downloaded
        for f in self._files:
            if f.id == file_id and f.is_video:
                raise AssertionError(f"Video file {file_id} must NEVER be downloaded!")
        self.downloaded_photo_ids.append(file_id)
        return self._photo_bytes[file_id]

    def get_file_metadata(self, file_id: str) -> DriveFile:
        seq = self._metadata_sequence.get(file_id)
        if seq:
            return seq.pop(0)
        for f in self._files:
            if f.id == file_id:
                return f
        raise KeyError(file_id)

    def fetch_video_thumbnail(self, thumbnail_link: str, size: int = 1200) -> bytes:
        self.fetched_thumb_urls.append(thumbnail_link)
        return self._thumb_bytes[thumbnail_link]

    def trash_file(self, file_id: str) -> None:
        self.trashed_ids.append(file_id)


class FakeVisionEmbedder:
    def __init__(self, eyes_by_call: list[float] | None = None) -> None:
        self._eyes = list(eyes_by_call or [])
        self._idx = 0

    def analyze_image(self, image_bytes: bytes, mime_type: str = "image/jpeg") -> VisionResult:
        eyes = self._eyes[self._idx] if self._idx < len(self._eyes) else 0.95
        self._idx += 1
        return VisionResult(
            tags=["로빈", "웃음", "robin", "smile"],
            mood="행복",
            age_label="18개월",
            face_bbox={"x": 0.3, "y": 0.2, "w": 0.4, "h": 0.4},
            eyes_open_score=eyes,
        )

    def embed_asset(self, vision: VisionResult, filename: str = "") -> list[float]:
        # Deterministic 768-dim embedding
        base = 0.5 if "robin" in vision.tags else 0.1
        return [base] + [0.01] * 767


class FakeVaultStorage:
    def __init__(self, *, fail_on_put: bool = False) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.fail_on_put = fail_on_put

    def put_object(self, key: str, data: bytes, content_type: str) -> str:
        if self.fail_on_put:
            raise RuntimeError("S3 unavailable")
        self.objects[key] = (data, content_type)
        return key


class FakeVaultRepository:
    def __init__(self, pre_ignored: set[str] | None = None) -> None:
        self.assets: dict[str, VaultAssetRecord] = {}
        self.ignored_hashes: dict[str, tuple[str, str]] = {
            h: ("old", "burst_duplicate") for h in (pre_ignored or set())
        }

    def is_hash_ignored(self, phash: str) -> bool:
        return phash in self.ignored_hashes

    def has_drive_file(self, drive_file_id: str) -> bool:
        return drive_file_id in self.assets

    def save_asset(self, asset: VaultAssetRecord) -> int:
        self.assets[asset.drive_file_id] = asset
        return len(self.assets)

    def record_ignored_hash(self, phash: str, drive_file_id: str, reason: str) -> None:
        self.ignored_hashes.setdefault(phash, (drive_file_id, reason))


def test_sync_clusters_burst_picks_sharpest_eyes_open_winner_and_trashes():
    t0 = datetime(2026, 7, 10, 9, 0, 0, tzinfo=timezone.utc)
    # 3 burst photos of the same scene within 20s + 1 later distinct photo
    blurry = _make_jpeg((2400, 1800), color=(40, 100, 180), blur=5.0)
    sharp_closed = _make_jpeg((2400, 1800), color=(40, 100, 180), blur=0.0)
    sharp_open = _make_jpeg((2400, 1800), color=(40, 100, 180), blur=0.5)
    later = _make_jpeg((1000, 800), color=(210, 80, 60), blur=0.0)

    files = [
        DriveFile("p1", "IMG_001.jpg", "image/jpeg", t0),
        DriveFile("p2", "IMG_002.jpg", "image/jpeg", t0 + timedelta(seconds=5)),
        DriveFile("p3", "IMG_003.jpg", "image/jpeg", t0 + timedelta(seconds=10)),
        DriveFile("p4", "IMG_004.jpg", "image/jpeg", t0 + timedelta(seconds=300)),
    ]
    drive = FakeDriveClient(
        files,
        {"p1": blurry, "p2": sharp_closed, "p3": sharp_open, "p4": later},
    )
    # p1: blurry eyes-open, p2: sharp eyes-closed, p3: sharp eyes-open, p4: later eyes-open
    vision = FakeVisionEmbedder(eyes_by_call=[0.9, 0.1, 0.95, 0.9])
    storage = FakeVaultStorage()
    repo = FakeVaultRepository()

    worker = VaultSyncWorker(
        drive=drive,
        vision=vision,
        storage=storage,
        repo=repo,
        inbox_folder_id="inbox-123",
        sleep_fn=lambda _: None,
    )
    report = worker.run_once()

    assert report.errors == []
    assert report.photos_scanned == 4
    assert report.clusters_formed == 2
    assert report.winners_stored == 2
    assert report.duplicates_ignored == 2
    assert report.files_trashed == 4

    assert set(repo.assets.keys()) == {"p3", "p4"}
    winner = repo.assets["p3"]
    assert winner.source_type == "photo"
    assert max(winner.width, winner.height) <= 1600
    assert len(winner.embedding) == 768
    assert "로빈" in winner.tags and "robin" in winner.tags
    assert set(drive.trashed_ids) == {"p1", "p2", "p3", "p4"}
    assert len(storage.objects) == 2


def test_sync_skips_pre_ignored_hash_and_trashes_duplicate():
    from worker.image_ops import compute_phash

    t0 = datetime(2026, 7, 10, 9, 0, 0, tzinfo=timezone.utc)
    img = _make_jpeg((640, 480), color=(50, 120, 90))
    phash = compute_phash(img)

    drive = FakeDriveClient([DriveFile("dup1", "dup.jpg", "image/jpeg", t0)], {"dup1": img})
    storage = FakeVaultStorage()
    repo = FakeVaultRepository(pre_ignored={phash})

    worker = VaultSyncWorker(
        drive=drive,
        vision=FakeVisionEmbedder(),
        storage=storage,
        repo=repo,
        inbox_folder_id="inbox-123",
        sleep_fn=lambda _: None,
    )
    report = worker.run_once()

    assert report.already_ignored_skipped == 1
    assert report.winners_stored == 0
    assert report.files_trashed == 1
    assert drive.trashed_ids == ["dup1"]
    assert storage.objects == {}


def test_sync_videos_never_download_and_retry_pending_thumbnails():
    t0 = datetime(2026, 7, 10, 11, 0, 0, tzinfo=timezone.utc)
    thumb_img = _make_jpeg((1200, 900), color=(90, 60, 180))

    v_ready = DriveFile(
        "v1",
        "clip1.mp4",
        "video/mp4",
        t0,
        thumbnail_link="https://lh3.googleusercontent.com/abc=s220",
    )
    v_retry_ok = DriveFile("v2", "clip2.mp4", "video/mp4", t0, thumbnail_link=None)
    v_still_pending = DriveFile("v3", "clip3.mp4", "video/mp4", t0, thumbnail_link=None)

    expected_v1_url = "https://lh3.googleusercontent.com/abc=s1200"
    expected_v2_url = "https://lh3.googleusercontent.com/xyz=s1200"

    drive = FakeDriveClient(
        [v_ready, v_retry_ok, v_still_pending],
        photo_bytes={},
        thumb_bytes={expected_v1_url: thumb_img, expected_v2_url: thumb_img},
        metadata_sequence={
            "v2": [
                DriveFile("v2", "clip2.mp4", "video/mp4", t0, thumbnail_link=None),
                DriveFile(
                    "v2",
                    "clip2.mp4",
                    "video/mp4",
                    t0,
                    thumbnail_link="https://lh3.googleusercontent.com/xyz=s220",
                ),
            ],
            "v3": [
                DriveFile("v3", "clip3.mp4", "video/mp4", t0, thumbnail_link=None),
                DriveFile("v3", "clip3.mp4", "video/mp4", t0, thumbnail_link=None),
                DriveFile("v3", "clip3.mp4", "video/mp4", t0, thumbnail_link=None),
            ],
        },
    )
    storage = FakeVaultStorage()
    repo = FakeVaultRepository()
    sleeps: list[float] = []

    worker = VaultSyncWorker(
        drive=drive,
        vision=FakeVisionEmbedder(),
        storage=storage,
        repo=repo,
        inbox_folder_id="inbox-123",
        video_thumb_max_retries=3,
        video_thumb_retry_delay=2.5,
        sleep_fn=sleeps.append,
    )
    report = worker.run_once()

    assert report.errors == []
    assert report.videos_scanned == 3
    assert report.videos_indexed == 2
    assert report.videos_pending_retry == 1
    # Videos NEVER downloaded
    assert drive.downloaded_photo_ids == []
    assert drive.fetched_thumb_urls == [expected_v1_url, expected_v2_url]
    # Pending video is NOT trashed; indexed videos ARE trashed
    assert set(drive.trashed_ids) == {"v1", "v2"}
    assert "v3" not in drive.trashed_ids
    assert repo.assets["v1"].source_type == "video_thumbnail"
    assert repo.assets["v2"].source_type == "video_thumbnail"
    assert len(sleeps) >= 1


def test_storage_failure_does_not_trash_raw_files():
    t0 = datetime(2026, 7, 10, 9, 0, 0, tzinfo=timezone.utc)
    img = _make_jpeg((640, 480), color=(80, 150, 200))
    drive = FakeDriveClient([DriveFile("p1", "safe.jpg", "image/jpeg", t0)], {"p1": img})
    storage = FakeVaultStorage(fail_on_put=True)
    repo = FakeVaultRepository()

    worker = VaultSyncWorker(
        drive=drive,
        vision=FakeVisionEmbedder(),
        storage=storage,
        repo=repo,
        inbox_folder_id="inbox-123",
        sleep_fn=lambda _: None,
    )
    report = worker.run_once()

    assert len(report.errors) == 1
    assert report.winners_stored == 0
    assert drive.trashed_ids == []


def test_rewrite_thumbnail_url_variants():
    assert (
        rewrite_thumbnail_url("https://lh3.googleusercontent.com/id=s220", 1200)
        == "https://lh3.googleusercontent.com/id=s1200"
    )
    assert (
        rewrite_thumbnail_url("https://lh3.googleusercontent.com/id=s220&authuser=0", 1200)
        == "https://lh3.googleusercontent.com/id=s1200&authuser=0"
    )
    assert (
        rewrite_thumbnail_url("https://lh3.googleusercontent.com/id", 1200)
        == "https://lh3.googleusercontent.com/id=s1200"
    )


def test_gemini_vision_embedder_mocked_http():
    embedder = GeminiVisionEmbedder(api_key="test-key")
    vision_payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "tags": ["로빈", "공원", "robin", "park"],
                                    "mood": "행복",
                                    "age_label": "15개월",
                                    "face_bbox": {"x": 0.2, "y": 0.1, "w": 0.3, "h": 0.3},
                                    "eyes_open_score": 0.92,
                                }
                            )
                        }
                    ]
                }
            }
        ]
    }
    embed_payload = {"embedding": {"values": [0.25] * 768}}

    mock_vision_resp = MagicMock()
    mock_vision_resp.json.return_value = vision_payload
    mock_embed_resp = MagicMock()
    mock_embed_resp.json.return_value = embed_payload

    with patch("worker.clients.httpx.post", side_effect=[mock_vision_resp, mock_embed_resp]):
        vision = embedder.analyze_image(b"jpeg-bytes")
        vec = embedder.embed_asset(vision, filename="park.jpg")

    assert vision.tags == ["로빈", "공원", "robin", "park"]
    assert vision.mood == "행복"
    assert vision.eyes_open_score == 0.92
    assert len(vec) == 768
    assert PostgresVaultRepository._vector_literal([0.5, -0.25]) == "[0.500000,-0.250000]"
