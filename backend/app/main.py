"""Robin Studio FastAPI application."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from verticals.base import VerticalRegistry, build_default_registry

from .config import get_settings
from .fonts import FONTS, font_path
from .routes_sessions import build_sessions_router
from .session_store import (
    InMemoryOutputStore,
    InMemorySessionRepository,
    OutputStore,
    PostgresSessionRepository,
    S3OutputStore,
    SessionRepository,
)


def create_app(
    *,
    session_repo: SessionRepository | None = None,
    output_store: OutputStore | None = None,
    vertical_registry: VerticalRegistry | None = None,
    use_in_memory: bool = False,
) -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=settings.version)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if session_repo is None:
        session_repo = (
            InMemorySessionRepository()
            if use_in_memory
            else PostgresSessionRepository(settings.database_url)
        )
    if output_store is None:
        output_store = (
            InMemoryOutputStore()
            if use_in_memory
            else S3OutputStore(
                endpoint_url=settings.s3_endpoint_url,
                access_key=settings.s3_access_key,
                secret_key=settings.s3_secret_key,
                bucket=settings.s3_bucket,
            )
        )
    if vertical_registry is None:
        vertical_registry = build_default_registry(gemini_api_key=settings.gemini_api_key)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "app": settings.app_name, "version": settings.version}

    @app.get("/health/fonts")
    def health_fonts() -> dict:
        result = {}
        for name in FONTS:
            try:
                font_path(name, settings.fonts_dir)
                result[name] = True
            except FileNotFoundError:
                result[name] = False
        return {"fonts": result}

    app.include_router(
        build_sessions_router(
            repo=session_repo,
            output_store=output_store,
            registry=vertical_registry,
            fonts_dir=settings.fonts_dir,
        )
    )

    return app


app = create_app()
