"""Shared Gemini REST endpoint & header helpers supporting both AI Studio (AIza) and Vertex Express (AQ.)."""
from __future__ import annotations

AI_STUDIO_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
VERTEX_EXPRESS_BASE_URL = "https://aiplatform.googleapis.com/v1/publishers/google/models"


def is_vertex_express_key(api_key: str) -> bool:
    """Vertex AI Express Mode API keys use the `AQ.` prefix."""
    return api_key.strip().startswith("AQ.")


def gemini_base_url(api_key: str) -> str:
    """Return the correct REST base URL for either an AI Studio or Vertex Express key."""
    return VERTEX_EXPRESS_BASE_URL if is_vertex_express_key(api_key) else AI_STUDIO_BASE_URL


def gemini_headers(api_key: str) -> dict[str, str]:
    """Pass API key via HTTP header so it works on both gateways and never leaks in URLs."""
    return {"x-goog-api-key": api_key.strip()}
