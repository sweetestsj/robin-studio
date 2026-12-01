"""Robin Studio FastAPI application."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .fonts import FONTS, font_path


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=settings.version)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_methods=["*"],
        allow_headers=["*"],
    )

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

    return app


app = create_app()
