"""Resumable CLI to backfill rich 1-sentence scene captions & refreshed embeddings for existing Vault photos.

Usage (inside backend container):
    python -m worker.backfill_captions
    python -m worker.backfill_captions --limit 100
    python -m worker.backfill_captions --force
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from typing import Callable

import boto3
import psycopg

from app.config import get_settings
from worker.clients import GeminiVisionEmbedder, VisionEmbedder


@dataclass
class BackfillReport:
    total_candidates: int = 0
    updated: int = 0
    failed: int = 0


def backfill_assets(
    rows: list[tuple[int, str]],
    *,
    load_bytes: Callable[[str], bytes],
    vision: VisionEmbedder,
    update_row: Callable[[int, str, list[str], str | None, str | None, dict[str, float] | None, list[float]], None],
    on_progress: Callable[[int, int, int, str], None] | None = None,
) -> BackfillReport:
    """Core hermetic backfill loop: download image -> Gemini Vision caption/tags -> embed -> update row."""
    report = BackfillReport(total_candidates=len(rows))
    for idx, (asset_id, s3_key) in enumerate(rows, start=1):
        try:
            raw = load_bytes(s3_key)
            res = vision.analyze_image(raw, mime_type="image/jpeg")
            vec = vision.embed_asset(res, filename=s3_key.rsplit("/", 1)[-1])
            caption = res.caption or ", ".join(res.tags[:6]) or "family photo"
            update_row(
                asset_id,
                caption,
                res.tags,
                res.mood,
                res.age_label,
                res.face_bbox,
                vec,
            )
            report.updated += 1
            if on_progress is not None:
                on_progress(idx, report.total_candidates, asset_id, caption)
        except Exception as exc:
            report.failed += 1
            print(f"[WARN] asset_id={asset_id} ({s3_key}) failed: {exc}", file=sys.stderr, flush=True)
    return report


def run_backfill(*, limit: int | None = None, force: bool = False) -> BackfillReport:
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("ROBIN_GEMINI_API_KEY is required to run caption backfill.")

    vision = GeminiVisionEmbedder(
        api_key=settings.gemini_api_key,
        vision_model=settings.gemini_vision_model,
        embedding_model=settings.gemini_embedding_model,
    )
    s3 = boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
    )

    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("ALTER TABLE vault_assets ADD COLUMN IF NOT EXISTS caption TEXT")
            conn.commit()
            where_clause = "" if force else "WHERE caption IS NULL OR caption = ''"
            limit_clause = f"LIMIT {int(limit)}" if limit is not None else ""
            cur.execute(
                f"SELECT id, s3_key FROM vault_assets {where_clause} ORDER BY taken_at ASC NULLS LAST, id ASC {limit_clause}"
            )
            rows = [(int(r[0]), str(r[1])) for r in cur.fetchall()]

    print(f"Found {len(rows)} Vault asset(s) to backfill.", flush=True)
    if not rows:
        return BackfillReport()

    def _load_bytes(s3_key: str) -> bytes:
        resp = s3.get_object(Bucket=settings.s3_bucket, Key=s3_key)
        return resp["Body"].read()

    def _update_row(
        asset_id: int,
        caption: str,
        tags: list[str],
        mood: str | None,
        age_label: str | None,
        face_bbox: dict[str, float] | None,
        embedding: list[float],
    ) -> None:
        vec_literal = "[" + ",".join(f"{v:.6f}" for v in embedding) + "]"
        with psycopg.connect(settings.database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE vault_assets
                    SET caption = %s,
                        tags = %s::jsonb,
                        mood = %s,
                        age_label = %s,
                        face_bbox = %s::jsonb,
                        embedding = %s::vector
                    WHERE id = %s
                    """,
                    (
                        caption,
                        json.dumps(tags, ensure_ascii=False),
                        mood,
                        age_label,
                        json.dumps(face_bbox) if face_bbox is not None else None,
                        vec_literal,
                        asset_id,
                    ),
                )
                conn.commit()

    def _progress(idx: int, total: int, asset_id: int, caption: str) -> None:
        short = caption if len(caption) <= 72 else caption[:71] + "…"
        print(f"[{idx}/{total}] asset_id={asset_id} -> {short}", flush=True)

    return backfill_assets(
        rows,
        load_bytes=_load_bytes,
        vision=vision,
        update_row=_update_row,
        on_progress=_progress,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill rich 1-sentence scene captions and refreshed embeddings for existing Vault photos."
    )
    parser.add_argument("--limit", type=int, default=None, help="Max number of assets to process in this run")
    parser.add_argument("--force", action="store_true", help="Re-caption assets that already have a caption")
    args = parser.parse_args()
    report = run_backfill(limit=args.limit, force=args.force)
    print(
        f"Done! updated={report.updated}, failed={report.failed}, total={report.total_candidates}",
        flush=True,
    )


if __name__ == "__main__":
    main()
