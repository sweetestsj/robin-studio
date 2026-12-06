"""Hermetic tests for Gemini REST gateway helpers."""
from __future__ import annotations

from app.gemini_http import (
    AI_STUDIO_BASE_URL,
    VERTEX_EXPRESS_BASE_URL,
    gemini_base_url,
    gemini_headers,
)


def test_defaults_to_ai_studio_with_header_auth(monkeypatch):
    monkeypatch.delenv("ROBIN_GEMINI_BASE_URL", raising=False)
    assert gemini_base_url("AQ.Ab8RN6Example") == AI_STUDIO_BASE_URL
    assert gemini_base_url("AIzaSyExample") == AI_STUDIO_BASE_URL
    assert gemini_headers("AQ.Ab8RN6Example") == {"x-goog-api-key": "AQ.Ab8RN6Example"}


def test_respects_custom_base_url_override(monkeypatch):
    monkeypatch.setenv("ROBIN_GEMINI_BASE_URL", VERTEX_EXPRESS_BASE_URL)
    assert gemini_base_url("AQ.Ab8RN6Example") == VERTEX_EXPRESS_BASE_URL
