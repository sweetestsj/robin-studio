"""External service protocols and production clients for the Vault Worker.

All protocols are designed for clean dependency injection so unit and integration
tests remain 100% hermetic without contacting Google Drive, Gemini, S3, or Postgres.
"""
from __future__ import annotations

import base64
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

import boto3
import httpx
import psycopg
from botocore.exceptions import ClientError

from .models import DriveFile, VaultAssetRecord, VisionResult

_THUMB_SIZE_RE = re.compile(r"=s\d+(?=$|[&?])")


def rewrite_thumbnail_url(url: str, size: int = 1200) -> str:
    """Normalize a Google Drive thumbnailLink to request `=s{size}` resolution."""
    if not url:
        raise ValueError("thumbnail_link must be non-empty")
    if _THUMB_SIZE_RE.search(url):
        return _THUMB_SIZE_RE.sub(f"=s{size}", url)
    return f"{url}=s{size}"


def _parse_rfc3339(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# ---------------------------------------------------------------------------
# Protocols
# ---------------------------------------------------------------------------


class DriveClient(Protocol):
    def list_inbox_files(self, folder_id: str) -> list[DriveFile]: ...

    def download_photo(self, file_id: str) -> bytes: ...

    def get_file_metadata(self, file_id: str) -> DriveFile: ...

    def fetch_video_thumbnail(self, thumbnail_link: str, size: int = 1200) -> bytes: ...

    def trash_file(self, file_id: str) -> None: ...


class VisionEmbedder(Protocol):
    def analyze_image(self, image_bytes: bytes, mime_type: str = "image/jpeg") -> VisionResult: ...

    def embed_asset(self, vision: VisionResult, filename: str = "") -> list[float]: ...


class VaultStorage(Protocol):
    def put_object(self, key: str, data: bytes, content_type: str) -> str: ...


class VaultRepository(Protocol):
    def is_hash_ignored(self, phash: str) -> bool: ...

    def has_drive_file(self, drive_file_id: str) -> bool: ...

    def save_asset(self, asset: VaultAssetRecord) -> int: ...

    def record_ignored_hash(self, phash: str, drive_file_id: str, reason: str) -> None: ...


# ---------------------------------------------------------------------------
# Production implementations
# ---------------------------------------------------------------------------


class GoogleDriveClient:
    """Google Drive v3 client authenticated via a Service Account."""

    SCOPES = ("https://www.googleapis.com/auth/drive",)

    def __init__(self, service_account_json: str, timeout: float = 30.0) -> None:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        self._request_cls = Request
        self._timeout = timeout

        if service_account_json.strip().startswith("{"):
            info = json.loads(service_account_json)
            creds = service_account.Credentials.from_service_account_info(
                info, scopes=list(self.SCOPES)
            )
        else:
            path = Path(service_account_json)
            creds = service_account.Credentials.from_service_account_file(
                str(path), scopes=list(self.SCOPES)
            )
        self._creds = creds
        self._service = build("drive", "v3", credentials=creds, cache_discovery=False)

    @staticmethod
    def _to_drive_file(item: dict[str, Any]) -> DriveFile:
        raw_size = item.get("size")
        return DriveFile(
            id=item["id"],
            name=item.get("name", item["id"]),
            mime_type=item.get("mimeType", "application/octet-stream"),
            created_time=_parse_rfc3339(item.get("createdTime")),
            modified_time=(
                _parse_rfc3339(item["modifiedTime"]) if item.get("modifiedTime") else None
            ),
            thumbnail_link=item.get("thumbnailLink"),
            size=int(raw_size) if raw_size is not None else None,
        )

    def list_inbox_files(self, folder_id: str) -> list[DriveFile]:
        files: list[DriveFile] = []
        page_token: str | None = None
        query = f"'{folder_id}' in parents and trashed = false"
        while True:
            resp = (
                self._service.files()
                .list(
                    q=query,
                    pageSize=100,
                    pageToken=page_token,
                    fields=(
                        "nextPageToken, "
                        "files(id, name, mimeType, createdTime, modifiedTime, thumbnailLink, size)"
                    ),
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            for item in resp.get("files", []):
                files.append(self._to_drive_file(item))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return files

    def download_photo(self, file_id: str) -> bytes:
        from googleapiclient.http import MediaIoBaseDownload

        request = self._service.files().get_media(fileId=file_id, supportsAllDrives=True)
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return buf.getvalue()

    def get_file_metadata(self, file_id: str) -> DriveFile:
        item = (
            self._service.files()
            .get(
                fileId=file_id,
                fields="id, name, mimeType, createdTime, modifiedTime, thumbnailLink, size",
                supportsAllDrives=True,
            )
            .execute()
        )
        return self._to_drive_file(item)

    def fetch_video_thumbnail(self, thumbnail_link: str, size: int = 1200) -> bytes:
        url = rewrite_thumbnail_url(thumbnail_link, size=size)
        if not self._creds.valid:
            self._creds.refresh(self._request_cls())
        headers = {"Authorization": f"Bearer {self._creds.token}"}
        resp = httpx.get(url, headers=headers, follow_redirects=True, timeout=self._timeout)
        resp.raise_for_status()
        return resp.content

    def trash_file(self, file_id: str) -> None:
        self._service.files().update(
            fileId=file_id,
            body={"trashed": True},
            supportsAllDrives=True,
        ).execute()


class GeminiVisionEmbedder:
    """Gemini REST API client for Vision tagging and 768-dim text embeddings."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
    VISION_PROMPT = (
        "Analyze this family photo and return ONLY valid JSON with keys:\n"
        '- "caption": concise 1-sentence visual description of what the child is wearing, holding, doing, facial expression, and setting/background (e.g. "Baby Robin in a cream onesie laughing while eating strawberries in a highchair at home")\n'
        '- "tags": array of concise Korean AND English tags covering location, activity, objects, clothing, and emotion (e.g. ["로빈", "웃음", "딸기", "먹방", "집", "robin", "smile", "strawberry", "eating", "highchair"])\n'
        '- "mood": short Korean mood label (e.g. "행복", "평온", "장난")\n'
        '- "age_label": approximate baby/child age label if visible else null (e.g. "6개월", "12개월", "2살")\n'
        '- "face_bbox": primary subject face bounding box normalized 0..1 as {"x": float, "y": float, "w": float, "h": float} or null\n'
        '- "eyes_open_score": float between 0.0 (eyes closed/blinking) and 1.0 (eyes clearly open)\n'
    )

    def __init__(
        self,
        api_key: str,
        vision_model: str = "gemini-flash-latest",
        embedding_model: str = "gemini-embedding-001",
        timeout: float = 30.0,
    ) -> None:
        self._api_key = api_key
        self._vision_model = vision_model
        self._embedding_model = embedding_model
        self._timeout = timeout

    def analyze_image(self, image_bytes: bytes, mime_type: str = "image/jpeg") -> VisionResult:
        import time

        from app.gemini_http import gemini_base_url, gemini_headers

        url = f"{gemini_base_url(self._api_key)}/{self._vision_model}:generateContent"
        b64 = base64.b64encode(image_bytes).decode("ascii")
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": self.VISION_PROMPT},
                        {"inlineData": {"mimeType": mime_type, "data": b64}},
                    ],
                }
            ],
            "generationConfig": {"responseMimeType": "application/json"},
        }
        resp = None
        for attempt in range(3):
            resp = httpx.post(
                url, headers=gemini_headers(self._api_key), json=payload, timeout=self._timeout
            )
            if getattr(resp, "status_code", 200) not in (429, 503) or attempt == 2:
                break
            time.sleep(1.5 * (attempt + 1))
        assert resp is not None
        resp.raise_for_status()
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text)
        if isinstance(parsed, list):
            parsed = parsed[0] if parsed and isinstance(parsed[0], dict) else {}
        if not isinstance(parsed, dict):
            parsed = {}
        raw_eyes = parsed.get("eyes_open_score")
        raw_bbox = parsed.get("face_bbox")
        raw_tags = parsed.get("tags") or []
        return VisionResult(
            tags=[str(t) for t in raw_tags if str(t).strip()] if isinstance(raw_tags, list) else [],
            mood=str(parsed["mood"]) if parsed.get("mood") else None,
            age_label=str(parsed["age_label"]) if parsed.get("age_label") else None,
            face_bbox=raw_bbox if isinstance(raw_bbox, dict) else None,
            eyes_open_score=float(raw_eyes) if raw_eyes is not None else 1.0,
            caption=str(parsed.get("caption") or "").strip(),
        )

    def embed_asset(self, vision: VisionResult, filename: str = "") -> list[float]:
        from app.gemini_http import gemini_base_url, gemini_headers

        summary_parts: list[str] = []
        if vision.caption:
            summary_parts.append(vision.caption)
        summary_parts.extend(vision.tags)
        if vision.mood:
            summary_parts.append(vision.mood)
        if vision.age_label:
            summary_parts.append(vision.age_label)
        if filename:
            summary_parts.append(filename)
        text = ", ".join(summary_parts) or "family photo"

        url = f"{gemini_base_url(self._api_key)}/{self._embedding_model}:embedContent"
        payload = {
            "content": {"parts": [{"text": text}]},
            "outputDimensionality": 768,
        }
        resp = httpx.post(
            url, headers=gemini_headers(self._api_key), json=payload, timeout=self._timeout
        )
        resp.raise_for_status()
        values = resp.json()["embedding"]["values"]
        return [float(v) for v in values]


class S3VaultStorage:
    """S3-compatible object storage (MinIO locally, Cloudflare R2 in production)."""

    def __init__(
        self,
        endpoint_url: str,
        access_key: str,
        secret_key: str,
        bucket: str,
    ) -> None:
        self._bucket = bucket
        self._bucket_ready = False
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
        )

    def _ensure_bucket(self) -> None:
        if self._bucket_ready:
            return
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except ClientError:
            self._client.create_bucket(Bucket=self._bucket)
        self._bucket_ready = True

    def put_object(self, key: str, data: bytes, content_type: str) -> str:
        self._ensure_bucket()
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return key


class PostgresVaultRepository:
    """PostgreSQL (pgvector) repository for `vault_assets` and `ignored_hashes`."""

    def __init__(self, database_url: str) -> None:
        self._database_url = database_url
        self._schema_checked = False

    def _ensure_caption_column(self, cur) -> None:
        if not self._schema_checked:
            cur.execute("ALTER TABLE vault_assets ADD COLUMN IF NOT EXISTS caption TEXT")
            self._schema_checked = True

    @staticmethod
    def _vector_literal(embedding: list[float]) -> str:
        return "[" + ",".join(f"{v:.6f}" for v in embedding) + "]"

    def is_hash_ignored(self, phash: str) -> bool:
        with psycopg.connect(self._database_url) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM ignored_hashes WHERE phash = %s LIMIT 1", (phash,))
                return cur.fetchone() is not None

    def has_drive_file(self, drive_file_id: str) -> bool:
        with psycopg.connect(self._database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM vault_assets WHERE drive_file_id = %s LIMIT 1",
                    (drive_file_id,),
                )
                return cur.fetchone() is not None

    def save_asset(self, asset: VaultAssetRecord) -> int:
        vec = self._vector_literal(asset.embedding)
        with psycopg.connect(self._database_url) as conn:
            with conn.cursor() as cur:
                self._ensure_caption_column(cur)
                cur.execute(
                    """
                    INSERT INTO vault_assets (
                        drive_file_id, s3_key, source_type, taken_at,
                        width, height, phash, sharpness,
                        tags, mood, age_label, face_bbox, caption, embedding
                    )
                    VALUES (
                        %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s::jsonb, %s, %s, %s::jsonb, %s, %s::vector
                    )
                    ON CONFLICT (drive_file_id) DO UPDATE SET
                        s3_key = EXCLUDED.s3_key,
                        source_type = EXCLUDED.source_type,
                        taken_at = EXCLUDED.taken_at,
                        width = EXCLUDED.width,
                        height = EXCLUDED.height,
                        phash = EXCLUDED.phash,
                        sharpness = EXCLUDED.sharpness,
                        tags = EXCLUDED.tags,
                        mood = EXCLUDED.mood,
                        age_label = EXCLUDED.age_label,
                        face_bbox = EXCLUDED.face_bbox,
                        caption = EXCLUDED.caption,
                        embedding = EXCLUDED.embedding
                    RETURNING id
                    """,
                    (
                        asset.drive_file_id,
                        asset.s3_key,
                        asset.source_type,
                        asset.taken_at,
                        asset.width,
                        asset.height,
                        asset.phash,
                        asset.sharpness,
                        json.dumps(asset.tags, ensure_ascii=False),
                        asset.mood,
                        asset.age_label,
                        json.dumps(asset.face_bbox) if asset.face_bbox is not None else None,
                        asset.caption,
                        vec,
                    ),
                )
                row = cur.fetchone()
                conn.commit()
                return int(row[0])

    def record_ignored_hash(self, phash: str, drive_file_id: str, reason: str) -> None:
        with psycopg.connect(self._database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO ignored_hashes (phash, drive_file_id, reason)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (phash) DO NOTHING
                    """,
                    (phash, drive_file_id, reason),
                )
                conn.commit()
