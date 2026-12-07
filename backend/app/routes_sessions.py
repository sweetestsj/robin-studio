"""FastAPI routes for Robin Studio sessions, iterative feedback, reset, and output serving."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.feedback_router import FeedbackKind, classify_feedback
from app.session_store import OutputStore, SessionRecord, SessionRepository, SessionVersionRecord
from verticals.base import DEFAULT_MEDIA_TYPES, MediaType, VerticalContext, VerticalId, VerticalRegistry


class CreateSessionRequest(BaseModel):
    vertical: VerticalId
    prompt: str = Field(..., min_length=1, max_length=2000)
    options: dict[str, Any] = Field(default_factory=dict)


class FeedbackRequest(BaseModel):
    feedback: str = Field(..., min_length=1, max_length=2000)


class SessionVersionResponse(BaseModel):
    id: int
    session_id: str
    version: int
    feedback: str | None
    feedback_kind: FeedbackKind | None
    spec: dict[str, Any]
    output_s3_key: str | None
    output_url: str | None
    media_type: MediaType
    created_at: datetime


class SessionResponse(BaseModel):
    id: str
    vertical: VerticalId
    prompt: str
    current_version: int
    created_at: datetime
    latest_output_url: str | None
    latest_media_type: MediaType
    versions: list[SessionVersionResponse]


def _build_output_url(request: Request, s3_key: str | None) -> str | None:
    if not s3_key:
        return None
    return f"/api/outputs/{s3_key}"


def _serialize_version(request: Request, v: SessionVersionRecord) -> SessionVersionResponse:
    return SessionVersionResponse(
        id=v.id,
        session_id=v.session_id,
        version=v.version,
        feedback=v.feedback,
        feedback_kind=v.feedback_kind,  # type: ignore[arg-type]
        spec=v.spec,
        output_s3_key=v.output_s3_key,
        output_url=_build_output_url(request, v.output_s3_key),
        media_type=v.media_type,
        created_at=v.created_at,
    )


def _serialize_session(request: Request, rec: SessionRecord) -> SessionResponse:
    versions = [_serialize_version(request, v) for v in rec.versions]
    latest = versions[-1] if versions else None
    return SessionResponse(
        id=rec.id,
        vertical=rec.vertical,
        prompt=rec.prompt,
        current_version=rec.current_version,
        created_at=rec.created_at,
        latest_output_url=latest.output_url if latest else None,
        latest_media_type=latest.media_type if latest else DEFAULT_MEDIA_TYPES[rec.vertical],
        versions=versions,
    )


def build_sessions_router(
    *,
    repo: SessionRepository,
    output_store: OutputStore,
    registry: VerticalRegistry,
    fonts_dir: str,
) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["sessions"])

    def _store_media(
        session_id: str,
        vertical: VerticalId,
        version_num: int,
        media_bytes: bytes | None,
        media_type: MediaType,
    ) -> str | None:
        if media_bytes is None:
            return None
        ext = "mp4" if media_type == "video/mp4" else "png"
        key = f"outputs/{vertical}/{session_id}/v{version_num}.{ext}"
        return output_store.put_bytes(key, media_bytes, media_type)

    @router.post("/sessions", response_model=SessionResponse, status_code=201)
    def create_session(payload: CreateSessionRequest, request: Request) -> SessionResponse:
        prompt = payload.prompt.strip()
        if not prompt:
            raise HTTPException(status_code=422, detail="프롬프트를 입력해 주세요.")

        handler = registry.get(payload.vertical)
        session = repo.create_session(payload.vertical, prompt)
        ctx = VerticalContext(
            fonts_dir=fonts_dir,
            session_id=session.id,
            version=1,
            options=payload.options,
        )
        from verticals.base import NoMatchingPhotoError

        try:
            output = handler.generate_draft(prompt, ctx)
        except NoMatchingPhotoError as exc:
            repo.reset_session(session.id)
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        s3_key = _store_media(
            session.id, payload.vertical, 1, output.media_bytes, output.media_type
        )
        repo.add_version(
            session.id,
            feedback=None,
            feedback_kind=None,
            spec=output.spec,
            output_s3_key=s3_key,
            media_type=output.media_type,
        )
        refreshed = repo.get_session(session.id)
        assert refreshed is not None
        return _serialize_session(request, refreshed)

    @router.get("/sessions", response_model=list[SessionResponse])
    def list_sessions(
        request: Request,
        vertical: VerticalId | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
    ) -> list[SessionResponse]:
        items = repo.list_sessions(vertical=vertical, limit=limit)
        return [_serialize_session(request, rec) for rec in items]

    @router.get("/sessions/{session_id}", response_model=SessionResponse)
    def get_session(session_id: str, request: Request) -> SessionResponse:
        rec = repo.get_session(session_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="세션을 찾을 수 없어요.")
        return _serialize_session(request, rec)

    @router.post("/sessions/{session_id}/feedback", response_model=SessionResponse)
    def apply_feedback(
        session_id: str, payload: FeedbackRequest, request: Request
    ) -> SessionResponse:
        rec = repo.get_session(session_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="세션을 찾을 수 없어요.")

        feedback_text = payload.feedback.strip()
        if not feedback_text:
            raise HTTPException(status_code=422, detail="수정 요청을 입력해 주세요.")

        decision = classify_feedback(feedback_text)
        if decision.kind == "reset":
            reset_rec = repo.reset_session(session_id)
            assert reset_rec is not None
            return _serialize_session(request, reset_rec)

        handler = registry.get(rec.vertical)
        prev_spec = rec.versions[-1].spec if rec.versions else {}
        next_version_num = rec.current_version + 1
        ctx = VerticalContext(
            fonts_dir=fonts_dir, session_id=session_id, version=next_version_num
        )
        output = handler.apply_feedback(rec.prompt, prev_spec, feedback_text, decision, ctx)
        s3_key = _store_media(
            session_id, rec.vertical, next_version_num, output.media_bytes, output.media_type
        )
        repo.add_version(
            session_id,
            feedback=feedback_text,
            feedback_kind=decision.kind,
            spec=output.spec,
            output_s3_key=s3_key,
            media_type=output.media_type,
        )
        refreshed = repo.get_session(session_id)
        assert refreshed is not None
        return _serialize_session(request, refreshed)

    @router.post("/sessions/{session_id}/reset", response_model=SessionResponse)
    def reset_session(session_id: str, request: Request) -> SessionResponse:
        rec = repo.reset_session(session_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="세션을 찾을 수 없어요.")
        return _serialize_session(request, rec)

    @router.get("/outputs/{s3_key:path}")
    def get_output_media(s3_key: str) -> Response:
        obj = output_store.get_bytes(s3_key)
        if obj is None:
            raise HTTPException(status_code=404, detail="출력 파일을 찾을 수 없어요.")
        data, content_type = obj
        return Response(content=data, media_type=content_type)

    return router
