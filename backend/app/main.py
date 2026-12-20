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
    vault_query=None,
    use_in_memory: bool = False,
    access_code: str | None = None,
) -> FastAPI:
    from verticals.vault_query import InMemoryVaultQuery, PostgresS3VaultQuery

    from .auth import install_passcode_gate

    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=settings.version)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    resolved_code = settings.access_code if access_code is None else access_code
    install_passcode_gate(app, resolved_code)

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
    if vault_query is None:
        if use_in_memory:
            vault_query = InMemoryVaultQuery()
        else:
            from worker.clients import GeminiVisionEmbedder
            from worker.models import VisionResult
            from worker.seed import LocalStubVisionEmbedder

            if settings.gemini_api_key:
                _embedder = GeminiVisionEmbedder(
                    api_key=settings.gemini_api_key,
                    vision_model=settings.gemini_vision_model,
                    embedding_model=settings.gemini_embedding_model,
                )

                def _embed_query(text: str) -> list[float]:
                    return _embedder.embed_asset(VisionResult(tags=[text]))

            else:
                _embed_query = LocalStubVisionEmbedder.embed_text

            vault_query = PostgresS3VaultQuery(
                database_url=settings.database_url,
                s3_endpoint_url=settings.s3_endpoint_url,
                s3_access_key=settings.s3_access_key,
                s3_secret_key=settings.s3_secret_key,
                s3_bucket=settings.s3_bucket,
                embed_fn=_embed_query,
            )
    if vertical_registry is None:
        vertical_registry = build_default_registry(
            gemini_api_key=settings.gemini_api_key,
            gemini_text_model=settings.gemini_script_model,
            gemini_image_model=settings.gemini_image_model,
            vault_query=vault_query,
        )

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "app": settings.app_name,
            "version": settings.version,
            "git_sha": settings.git_sha,
        }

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
