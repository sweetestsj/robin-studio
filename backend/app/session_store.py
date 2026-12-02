"""Session persistence (Postgres + InMemory) and output object storage (S3 + InMemory)."""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

import boto3
import psycopg
from botocore.exceptions import ClientError

from verticals.base import DEFAULT_MEDIA_TYPES, MediaType, VerticalId


@dataclass
class SessionVersionRecord:
    id: int
    session_id: str
    version: int
    feedback: str | None
    feedback_kind: str | None
    spec: dict[str, Any]
    output_s3_key: str | None
    media_type: MediaType
    created_at: datetime


@dataclass
class SessionRecord:
    id: str
    vertical: VerticalId
    prompt: str
    current_version: int
    created_at: datetime
    versions: list[SessionVersionRecord] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Protocols
# ---------------------------------------------------------------------------


class SessionRepository(Protocol):
    def create_session(self, vertical: VerticalId, prompt: str) -> SessionRecord: ...

    def add_version(
        self,
        session_id: str,
        *,
        feedback: str | None,
        feedback_kind: str | None,
        spec: dict[str, Any],
        output_s3_key: str | None,
        media_type: MediaType,
    ) -> SessionVersionRecord: ...

    def get_session(self, session_id: str) -> SessionRecord | None: ...

    def list_sessions(
        self, vertical: VerticalId | None = None, limit: int = 50
    ) -> list[SessionRecord]: ...

    def reset_session(self, session_id: str) -> SessionRecord | None: ...


class OutputStore(Protocol):
    def put_bytes(self, key: str, data: bytes, content_type: str) -> str: ...

    def get_bytes(self, key: str) -> tuple[bytes, str] | None: ...


# ---------------------------------------------------------------------------
# In-memory implementations (100% hermetic for tests & local dev without DB)
# ---------------------------------------------------------------------------


class InMemorySessionRepository:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionRecord] = {}
        self._next_version_id = 1

    def create_session(self, vertical: VerticalId, prompt: str) -> SessionRecord:
        sid = str(uuid.uuid4())
        rec = SessionRecord(
            id=sid,
            vertical=vertical,
            prompt=prompt,
            current_version=0,
            created_at=datetime.now(timezone.utc),
            versions=[],
        )
        self._sessions[sid] = rec
        return rec

    def add_version(
        self,
        session_id: str,
        *,
        feedback: str | None,
        feedback_kind: str | None,
        spec: dict[str, Any],
        output_s3_key: str | None,
        media_type: MediaType,
    ) -> SessionVersionRecord:
        rec = self._sessions[session_id]
        next_num = rec.current_version + 1
        ver = SessionVersionRecord(
            id=self._next_version_id,
            session_id=session_id,
            version=next_num,
            feedback=feedback,
            feedback_kind=feedback_kind,
            spec=spec,
            output_s3_key=output_s3_key,
            media_type=media_type,
            created_at=datetime.now(timezone.utc),
        )
        self._next_version_id += 1
        rec.versions.append(ver)
        rec.current_version = next_num
        return ver

    def get_session(self, session_id: str) -> SessionRecord | None:
        return self._sessions.get(session_id)

    def list_sessions(
        self, vertical: VerticalId | None = None, limit: int = 50
    ) -> list[SessionRecord]:
        items = list(self._sessions.values())
        if vertical is not None:
            items = [s for s in items if s.vertical == vertical]
        items.sort(key=lambda s: s.created_at, reverse=True)
        return items[:limit]

    def reset_session(self, session_id: str) -> SessionRecord | None:
        rec = self._sessions.get(session_id)
        if rec is None:
            return None
        rec.versions.clear()
        rec.current_version = 0
        return rec


class InMemoryOutputStore:
    def __init__(self) -> None:
        self._objects: dict[str, tuple[bytes, str]] = {}

    def put_bytes(self, key: str, data: bytes, content_type: str) -> str:
        self._objects[key] = (data, content_type)
        return key

    def get_bytes(self, key: str) -> tuple[bytes, str] | None:
        return self._objects.get(key)


# ---------------------------------------------------------------------------
# Production Postgres & S3 implementations
# ---------------------------------------------------------------------------


class PostgresSessionRepository:
    """PostgreSQL repository backed by `sessions` and `session_versions`."""

    def __init__(self, database_url: str) -> None:
        self._database_url = database_url

    def create_session(self, vertical: VerticalId, prompt: str) -> SessionRecord:
        sid = str(uuid.uuid4())
        with psycopg.connect(self._database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO sessions (id, vertical, prompt, current_version)
                    VALUES (%s, %s, %s, 0)
                    RETURNING created_at
                    """,
                    (sid, vertical, prompt),
                )
                created_at = cur.fetchone()[0]
                conn.commit()
        return SessionRecord(
            id=sid,
            vertical=vertical,
            prompt=prompt,
            current_version=0,
            created_at=created_at,
            versions=[],
        )

    def add_version(
        self,
        session_id: str,
        *,
        feedback: str | None,
        feedback_kind: str | None,
        spec: dict[str, Any],
        output_s3_key: str | None,
        media_type: MediaType,
    ) -> SessionVersionRecord:
        with psycopg.connect(self._database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE sessions SET current_version = current_version + 1 "
                    "WHERE id = %s RETURNING current_version",
                    (session_id,),
                )
                row = cur.fetchone()
                if row is None:
                    raise KeyError(f"Session not found: {session_id}")
                next_ver = int(row[0])
                cur.execute(
                    """
                    INSERT INTO session_versions (
                        session_id, version, feedback, feedback_kind, spec, output_s3_key
                    )
                    VALUES (%s, %s, %s, %s, %s::jsonb, %s)
                    RETURNING id, created_at
                    """,
                    (
                        session_id,
                        next_ver,
                        feedback,
                        feedback_kind,
                        json.dumps(spec, ensure_ascii=False),
                        output_s3_key,
                    ),
                )
                ver_id, created_at = cur.fetchone()
                conn.commit()
        return SessionVersionRecord(
            id=int(ver_id),
            session_id=session_id,
            version=next_ver,
            feedback=feedback,
            feedback_kind=feedback_kind,
            spec=spec,
            output_s3_key=output_s3_key,
            media_type=media_type,
            created_at=created_at,
        )

    def _load_versions(self, cur, session_id: str, vertical: VerticalId) -> list[SessionVersionRecord]:
        media_type = DEFAULT_MEDIA_TYPES[vertical]
        cur.execute(
            """
            SELECT id, version, feedback, feedback_kind, spec, output_s3_key, created_at
            FROM session_versions
            WHERE session_id = %s
            ORDER BY version ASC
            """,
            (session_id,),
        )
        versions: list[SessionVersionRecord] = []
        for row in cur.fetchall():
            spec_val = row[4] if isinstance(row[4], dict) else json.loads(row[4] or "{}")
            versions.append(
                SessionVersionRecord(
                    id=int(row[0]),
                    session_id=session_id,
                    version=int(row[1]),
                    feedback=row[2],
                    feedback_kind=row[3],
                    spec=spec_val,
                    output_s3_key=row[5],
                    media_type=media_type,
                    created_at=row[6],
                )
            )
        return versions

    def get_session(self, session_id: str) -> SessionRecord | None:
        with psycopg.connect(self._database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id::text, vertical, prompt, current_version, created_at "
                    "FROM sessions WHERE id = %s",
                    (session_id,),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                vertical: VerticalId = row[1]
                versions = self._load_versions(cur, row[0], vertical)
                return SessionRecord(
                    id=row[0],
                    vertical=vertical,
                    prompt=row[2],
                    current_version=int(row[3]),
                    created_at=row[4],
                    versions=versions,
                )

    def list_sessions(
        self, vertical: VerticalId | None = None, limit: int = 50
    ) -> list[SessionRecord]:
        with psycopg.connect(self._database_url) as conn:
            with conn.cursor() as cur:
                if vertical is not None:
                    cur.execute(
                        "SELECT id::text, vertical, prompt, current_version, created_at "
                        "FROM sessions WHERE vertical = %s ORDER BY created_at DESC LIMIT %s",
                        (vertical, limit),
                    )
                else:
                    cur.execute(
                        "SELECT id::text, vertical, prompt, current_version, created_at "
                        "FROM sessions ORDER BY created_at DESC LIMIT %s",
                        (limit,),
                    )
                rows = cur.fetchall()
                results: list[SessionRecord] = []
                for row in rows:
                    vid: VerticalId = row[1]
                    versions = self._load_versions(cur, row[0], vid)
                    results.append(
                        SessionRecord(
                            id=row[0],
                            vertical=vid,
                            prompt=row[2],
                            current_version=int(row[3]),
                            created_at=row[4],
                            versions=versions,
                        )
                    )
                return results

    def reset_session(self, session_id: str) -> SessionRecord | None:
        with psycopg.connect(self._database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE sessions SET current_version = 0 WHERE id = %s "
                    "RETURNING id::text, vertical, prompt, current_version, created_at",
                    (session_id,),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                cur.execute("DELETE FROM session_versions WHERE session_id = %s", (session_id,))
                conn.commit()
                return SessionRecord(
                    id=row[0],
                    vertical=row[1],
                    prompt=row[2],
                    current_version=0,
                    created_at=row[4],
                    versions=[],
                )


class S3OutputStore:
    """S3-compatible output artifact store (MinIO locally, R2 in production)."""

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

    def put_bytes(self, key: str, data: bytes, content_type: str) -> str:
        self._ensure_bucket()
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return key

    def get_bytes(self, key: str) -> tuple[bytes, str] | None:
        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=key)
        except ClientError:
            return None
        return resp["Body"].read(), resp.get("ContentType", "application/octet-stream")
