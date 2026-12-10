"""Data models for the Google Drive Vault Worker."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class DriveFile:
    """Metadata for a file discovered in the Google Drive /Robin-Inbox folder."""

    id: str
    name: str
    mime_type: str
    created_time: datetime
    modified_time: datetime | None = None
    thumbnail_link: str | None = None
    size: int | None = None

    @property
    def is_photo(self) -> bool:
        return self.mime_type.startswith("image/")

    @property
    def is_video(self) -> bool:
        return self.mime_type.startswith("video/")


@dataclass(frozen=True)
class VisionResult:
    """Structured vision analysis output for a photo or video thumbnail."""

    tags: list[str] = field(default_factory=list)
    mood: str | None = None
    age_label: str | None = None
    face_bbox: dict[str, float] | None = None
    eyes_open_score: float = 1.0
    caption: str = ""


@dataclass
class PhotoCandidate:
    """A downloaded photo candidate prepared for burst clustering and winner selection."""

    drive_file: DriveFile
    raw_bytes: bytes
    taken_at: datetime
    phash: str
    sharpness: float
    width: int
    height: int
    vision: VisionResult
    embedding: list[float] | None = None

    @property
    def eyes_open_score(self) -> float:
        return self.vision.eyes_open_score


@dataclass(frozen=True)
class VaultAssetRecord:
    """Row payload corresponding to the `vault_assets` table."""

    drive_file_id: str
    s3_key: str
    source_type: str  # 'photo' | 'video_thumbnail'
    taken_at: datetime
    width: int
    height: int
    phash: str
    sharpness: float
    tags: list[str]
    mood: str | None
    age_label: str | None
    face_bbox: dict[str, float] | None
    embedding: list[float]
    caption: str | None = None


@dataclass
class SyncReport:
    """Summary counts produced by a single VaultSyncWorker run."""

    photos_scanned: int = 0
    clusters_formed: int = 0
    winners_stored: int = 0
    duplicates_ignored: int = 0
    already_ignored_skipped: int = 0
    already_indexed_skipped: int = 0
    videos_scanned: int = 0
    videos_indexed: int = 0
    videos_pending_retry: int = 0
    files_trashed: int = 0
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "photos_scanned": self.photos_scanned,
            "clusters_formed": self.clusters_formed,
            "winners_stored": self.winners_stored,
            "duplicates_ignored": self.duplicates_ignored,
            "already_ignored_skipped": self.already_ignored_skipped,
            "already_indexed_skipped": self.already_indexed_skipped,
            "videos_scanned": self.videos_scanned,
            "videos_indexed": self.videos_indexed,
            "videos_pending_retry": self.videos_pending_retry,
            "files_trashed": self.files_trashed,
            "errors": list(self.errors),
        }
