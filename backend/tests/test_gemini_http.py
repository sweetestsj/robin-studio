"""Hermetic tests for Gemini REST gateway routing (AI Studio vs Vertex Express AQ. keys)."""
from __future__ import annotations

from app.gemini_http import (
    AI_STUDIO_BASE_URL,
    VERTEX_EXPRESS_BASE_URL,
    gemini_base_url,
    gemini_headers,
    is_vertex_express_key,
)


def test_vertex_express_aq_key_routes_to_aiplatform():
    assert is_vertex_express_key("AQ.Ab8RN6Example") is True
    assert gemini_base_url("AQ.Ab8RN6Example") == VERTEX_EXPRESS_BASE_URL
    assert gemini_headers("AQ.Ab8RN6Example") == {"x-goog-api-key": "AQ.Ab8RN6Example"}


def test_ai_studio_key_routes_to_generativelanguage():
    assert is_vertex_express_key("AIzaSyExample") is False
    assert gemini_base_url("AIzaSyExample") == AI_STUDIO_BASE_URL
    assert gemini_headers("AIzaSyExample") == {"x-goog-api-key": "AIzaSyExample"}
