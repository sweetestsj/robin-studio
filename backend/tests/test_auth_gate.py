"""Hermetic tests for optional Family Passcode Gate (ROBIN_ACCESS_CODE)."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app


def test_passcode_gate_disabled_by_default():
    app = create_app(use_in_memory=True, access_code="")
    client = TestClient(app)

    st = client.get("/api/auth/status")
    assert st.status_code == 200
    assert st.json() == {"required": False, "authenticated": True}
    assert client.get("/api/sessions").status_code == 200


def test_passcode_gate_blocks_unauthenticated_and_allows_signed_cookie():
    app = create_app(use_in_memory=True, access_code="robin2026")
    client = TestClient(app)

    # Health stays open for Docker healthchecks
    assert client.get("/health").status_code == 200

    # Status reports locked
    st = client.get("/api/auth/status")
    assert st.status_code == 200
    assert st.json() == {"required": True, "authenticated": False}

    # Protected API routes return 401 before login
    assert client.get("/api/sessions").status_code == 401
    assert (
        client.post(
            "/api/sessions",
            json={"vertical": "robin_4cut", "prompt": "테스트"},
        ).status_code
        == 401
    )

    # Wrong passcode rejected
    bad = client.post("/api/auth/login", json={"code": "wrong"})
    assert bad.status_code == 401

    # Correct passcode sets HttpOnly cookie and unlocks /api/*
    ok = client.post("/api/auth/login", json={"code": "robin2026"})
    assert ok.status_code == 200
    assert ok.json() == {"required": True, "authenticated": True}
    assert "robin_access" in ok.cookies

    assert client.get("/api/auth/status").json() == {"required": True, "authenticated": True}
    assert client.get("/api/sessions").status_code == 200

    # Logout re-locks
    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    assert client.get("/api/sessions").status_code == 401
