"""Shared Gemini REST endpoint & header helpers."""
from __future__ import annotations

import os

AI_STUDIO_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
VERTEX_EXPRESS_BASE_URL = "https://aiplatform.googleapis.com/v1/publishers/google/models"


def gemini_base_url(api_key: str = "") -> str:
    """Return the Gemini REST base URL (defaults to Google AI Studio, override via ROBIN_GEMINI_BASE_URL)."""
    override = os.getenv("ROBIN_GEMINI_BASE_URL", "").strip().rstrip("/")
    return override or AI_STUDIO_BASE_URL


def gemini_headers(api_key: str) -> dict[str, str]:
    """Pass API key via x-goog-api-key header (supports both AQ. and AIza keys, never leaks in URLs)."""
    return {"x-goog-api-key": api_key.strip()}
