"""Unattended Google Drive /Robin-Inbox -> Shared Vault synchronization orchestrator."""
from __future__ import annotations

import logging
import time
from collections.abc import Callable

from .clients import (
    DriveClient,
    VaultRepository,
    VaultStorage,
    VisionEmbedder,
    rewrite_thumbnail_url,
)
from .clustering import cluster_bursts, select_winner
from .image_ops import compute_phash, compute_sharpness, downscale_image, extract_taken_at
from .models import DriveFile, PhotoCandidate, SyncReport, VaultAssetRecord

logger = logging.getLogger(__name__)


class VaultSyncWorker:
    """Processes photos and videos from Google Drive /Robin-Inbox into the Shared Vault.

    Key guarantees:
    - Burst near-duplicate photos (<= 90s apart + pHash/embedding similarity) are clustered
      and reduced to 1 sharpest, eyes-open winner downscaled to max 1600px.
    - Loser hashes are recorded in `ignored_hashes`; all processed raw files are trashed
      from `/Robin-Inbox` only after the winner is persisted to S3 and Postgres.
    - Video files are NEVER downloaded; only their `thumbnailLink` (`=s1200`) is fetched,
      with retries when Google Drive is still generating the thumbnail. Videos whose
      thumbnails remain pending are left untrashed for the next cron run.
    """

    def __init__(
        self,
        *,
        drive: DriveClient,
        vision: VisionEmbedder,
        storage: VaultStorage,
        repo: VaultRepository,
        inbox_folder_id: str,
        max_image_dim: int = 1600,
        burst_window_seconds: int = 90,
        max_phash_distance: int = 12,
        min_embedding_similarity: float = 0.88,
        video_thumb_size: int = 1200,
        video_thumb_max_retries: int = 3,
        video_thumb_retry_delay: float = 5.0,
        target_format: str = "JPEG",
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._drive = drive
        self._vision = vision
        self._storage = storage
        self._repo = repo
        self._inbox_folder_id = inbox_folder_id
        self._max_image_dim = max_image_dim
        self._burst_window_seconds = burst_window_seconds
        self._max_phash_distance = max_phash_distance
        self._min_embedding_similarity = min_embedding_similarity
        self._video_thumb_size = video_thumb_size
        self._video_thumb_max_retries = video_thumb_max_retries
        self._video_thumb_retry_delay = video_thumb_retry_delay
        self._target_format = target_format
        self._sleep = sleep_fn

    def _build_s3_key(self, prefix: str, drive_file: DriveFile, taken_at) -> str:
        ext = "webp" if self._target_format.upper() == "WEBP" else "jpg"
        return f"vault/{prefix}/{taken_at:%Y}/{taken_at:%m}/{drive_file.id}.{ext}"

    def run_once(self) -> SyncReport:
        """Execute a single inbox sync pass and return a structured `SyncReport`."""
        report = SyncReport()
        files = self._drive.list_inbox_files(self._inbox_folder_id)

        photo_files = [f for f in files if f.is_photo]
        video_files = [f for f in files if f.is_video]

        self._process_photos(photo_files, report)
        self._process_videos(video_files, report)
        return report

    def _persist_candidates(self, candidates: list[PhotoCandidate], report: SyncReport) -> None:
        if not candidates:
            return
        clusters = cluster_bursts(
            candidates,
            max_time_delta_seconds=self._burst_window_seconds,
            max_phash_distance=self._max_phash_distance,
            min_embedding_similarity=self._min_embedding_similarity,
        )
        report.clusters_formed += len(clusters)

        content_type = "image/webp" if self._target_format.upper() == "WEBP" else "image/jpeg"
        for cluster in clusters:
            try:
                winner, losers = select_winner(cluster)
                s3_key = self._build_s3_key("photos", winner.drive_file, winner.taken_at)
                self._storage.put_object(s3_key, winner.raw_bytes, content_type)

                record = VaultAssetRecord(
                    drive_file_id=winner.drive_file.id,
                    s3_key=s3_key,
                    source_type="photo",
                    taken_at=winner.taken_at,
                    width=winner.width,
                    height=winner.height,
                    phash=winner.phash,
                    sharpness=winner.sharpness,
                    tags=winner.vision.tags,
                    mood=winner.vision.mood,
                    age_label=winner.vision.age_label,
                    face_bbox=winner.vision.face_bbox,
                    embedding=winner.embedding or [],
                    caption=winner.vision.caption or None,
                )
                self._repo.save_asset(record)
                report.winners_stored += 1

                for loser in losers:
                    self._repo.record_ignored_hash(
                        loser.phash, loser.drive_file.id, reason="burst_duplicate"
                    )
                    report.duplicates_ignored += 1

                # Trash processed raw files ONLY after winner is safely persisted
                for member in cluster:
                    self._drive.trash_file(member.drive_file.id)
                    report.files_trashed += 1
            except Exception as exc:
                logger.exception("Failed to persist photo cluster")
                report.errors.append(f"cluster:{cluster[0].drive_file.id}:{exc}")

    def _process_photos(self, photo_files: list[DriveFile], report: SyncReport) -> None:
        total = len(photo_files)
        buffer: list[PhotoCandidate] = []

        for f in photo_files:
            report.photos_scanned += 1
            if self._repo.has_drive_file(f.id):
                report.already_indexed_skipped += 1
                self._drive.trash_file(f.id)
                report.files_trashed += 1
                continue

            try:
                raw_bytes = self._drive.download_photo(f.id)
                phash = compute_phash(raw_bytes)
                if self._repo.is_hash_ignored(phash):
                    report.already_ignored_skipped += 1
                    self._drive.trash_file(f.id)
                    report.files_trashed += 1
                    continue

                taken_at = extract_taken_at(raw_bytes, fallback=f.created_time)
                sharpness = compute_sharpness(raw_bytes)
                # Downscale lightweight preview/final representation for vision analysis
                encoded, width, height, content_type = downscale_image(
                    raw_bytes,
                    max_dim=self._max_image_dim,
                    target_format=self._target_format,
                )
                vision = self._vision.analyze_image(encoded, mime_type=content_type)
                embedding = self._vision.embed_asset(vision, filename=f.name)
                cand = PhotoCandidate(
                    drive_file=f,
                    raw_bytes=encoded,
                    taken_at=taken_at,
                    phash=phash,
                    sharpness=sharpness,
                    width=width,
                    height=height,
                    vision=vision,
                    embedding=embedding,
                )

                # Flush completed burst window incrementally so progress is saved live & resumable
                if buffer and abs((cand.taken_at - buffer[-1].taken_at).total_seconds()) > self._burst_window_seconds:
                    self._persist_candidates(buffer, report)
                    buffer = []

                buffer.append(cand)
                if report.photos_scanned % 10 == 0 or report.photos_scanned == total:
                    logger.info(
                        "Ingest progress [%d/%d]: stored=%d skipped=%d errors=%d",
                        report.photos_scanned,
                        total,
                        report.winners_stored,
                        report.already_indexed_skipped + report.already_ignored_skipped,
                        len(report.errors),
                    )
            except Exception as exc:
                logger.exception("Failed to prepare photo %s", f.id)
                report.errors.append(f"photo:{f.id}:{exc}")

        self._persist_candidates(buffer, report)

    def _resolve_video_thumbnail_link(self, video_file: DriveFile) -> str | None:
        if video_file.thumbnail_link:
            return video_file.thumbnail_link
        for attempt in range(self._video_thumb_max_retries):
            if attempt > 0:
                self._sleep(self._video_thumb_retry_delay)
            refreshed = self._drive.get_file_metadata(video_file.id)
            if refreshed.thumbnail_link:
                return refreshed.thumbnail_link
        return None

    def _process_videos(self, video_files: list[DriveFile], report: SyncReport) -> None:
        for f in video_files:
            report.videos_scanned += 1
            if self._repo.has_drive_file(f.id):
                report.already_indexed_skipped += 1
                self._drive.trash_file(f.id)
                report.files_trashed += 1
                continue

            try:
                thumb_link = self._resolve_video_thumbnail_link(f)
                if not thumb_link:
                    # Leave untrashed so the next daily run can retry once Drive generates it
                    report.videos_pending_retry += 1
                    continue

                high_res_url = rewrite_thumbnail_url(thumb_link, size=self._video_thumb_size)
                thumb_bytes = self._drive.fetch_video_thumbnail(
                    high_res_url, size=self._video_thumb_size
                )
                phash = compute_phash(thumb_bytes)
                sharpness = compute_sharpness(thumb_bytes)
                encoded, width, height, content_type = downscale_image(
                    thumb_bytes,
                    max_dim=self._max_image_dim,
                    target_format=self._target_format,
                )
                vision = self._vision.analyze_image(encoded, mime_type=content_type)
                embedding = self._vision.embed_asset(vision, filename=f.name)

                s3_key = self._build_s3_key("videos", f, f.created_time)
                self._storage.put_object(s3_key, encoded, content_type)
                record = VaultAssetRecord(
                    drive_file_id=f.id,
                    s3_key=s3_key,
                    source_type="video_thumbnail",
                    taken_at=f.created_time,
                    width=width,
                    height=height,
                    phash=phash,
                    sharpness=sharpness,
                    tags=vision.tags,
                    mood=vision.mood,
                    age_label=vision.age_label,
                    face_bbox=vision.face_bbox,
                    embedding=embedding,
                    caption=vision.caption or None,
                )
                self._repo.save_asset(record)
                report.videos_indexed += 1

                self._drive.trash_file(f.id)
                report.files_trashed += 1
            except Exception as exc:
                logger.exception("Failed to index video thumbnail %s", f.id)
                report.errors.append(f"video:{f.id}:{exc}")
