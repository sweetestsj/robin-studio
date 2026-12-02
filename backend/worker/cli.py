"""CLI entrypoint for the unattended daily Google Drive Vault Worker."""
from __future__ import annotations

import argparse
import json
import logging
import time

from app.config import get_settings

from .clients import (
    GeminiVisionEmbedder,
    GoogleDriveClient,
    PostgresVaultRepository,
    S3VaultStorage,
)
from .sync import VaultSyncWorker

logger = logging.getLogger(__name__)


def build_worker_from_settings() -> VaultSyncWorker:
    settings = get_settings()
    if not settings.drive_inbox_folder_id:
        raise ValueError("ROBIN_DRIVE_INBOX_FOLDER_ID is required")
    if not settings.google_service_account_json:
        raise ValueError("ROBIN_GOOGLE_SERVICE_ACCOUNT_JSON is required")
    if not settings.gemini_api_key:
        raise ValueError("ROBIN_GEMINI_API_KEY is required")

    drive = GoogleDriveClient(settings.google_service_account_json)
    vision = GeminiVisionEmbedder(
        api_key=settings.gemini_api_key,
        vision_model=settings.gemini_vision_model,
        embedding_model=settings.gemini_embedding_model,
    )
    storage = S3VaultStorage(
        endpoint_url=settings.s3_endpoint_url,
        access_key=settings.s3_access_key,
        secret_key=settings.s3_secret_key,
        bucket=settings.s3_bucket,
    )
    repo = PostgresVaultRepository(settings.database_url)
    return VaultSyncWorker(
        drive=drive,
        vision=vision,
        storage=storage,
        repo=repo,
        inbox_folder_id=settings.drive_inbox_folder_id,
        max_image_dim=settings.worker_max_image_dim,
        burst_window_seconds=settings.worker_burst_window_seconds,
        video_thumb_max_retries=settings.worker_video_thumb_retries,
        video_thumb_retry_delay=settings.worker_video_thumb_retry_delay,
    )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(description="Robin Studio Google Drive Vault Worker")
    parser.add_argument(
        "--loop",
        action="store_true",
        help="Run continuously on a fixed interval instead of exiting after one pass.",
    )
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=86400,
        help="Seconds between runs when --loop is set (default: 86400 = daily).",
    )
    args = parser.parse_args(argv)

    worker = build_worker_from_settings()
    while True:
        report = worker.run_once()
        print(json.dumps(report.to_dict(), ensure_ascii=False))
        if not args.loop:
            return 0 if not report.errors else 1
        time.sleep(args.interval_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
