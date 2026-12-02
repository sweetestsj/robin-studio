"""Hermetic integration tests for /api/sessions, feedback routing, reset, and outputs."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.feedback_router import FeedbackDecision
from app.main import create_app
from verticals.base import (
    StubVerticalHandler,
    VerticalContext,
    VerticalOutput,
    VerticalRegistry,
    build_default_registry,
)


class PngStubVertical(StubVerticalHandler):
    """Stub vertical that emits minimal PNG bytes to test output storage & serving."""

    def generate_draft(self, prompt: str, context: VerticalContext) -> VerticalOutput:
        out = super().generate_draft(prompt, context)
        out.media_bytes = b"\x89PNG\r\n\x1a\nv1"
        return out

    def apply_feedback(
        self,
        prompt: str,
        prev_spec: dict,
        feedback: str,
        decision: FeedbackDecision,
        context: VerticalContext,
    ) -> VerticalOutput:
        out = super().apply_feedback(prompt, prev_spec, feedback, decision, context)
        out.media_bytes = f"\x89PNG\r\n\x1a\nv{context.version}".encode("latin1")
        return out


def _client() -> TestClient:
    registry = VerticalRegistry(
        {
            "robin_4cut": PngStubVertical("robin_4cut"),
            "card_news": StubVerticalHandler("card_news"),
            "cinematic": StubVerticalHandler("cinematic"),
        }
    )
    app = create_app(use_in_memory=True, vertical_registry=registry)
    return TestClient(app)


def test_session_create_iterate_serve_output_and_reset():
    client = _client()

    # 1. Create draft
    res = client.post(
        "/api/sessions",
        json={"vertical": "robin_4cut", "prompt": "놀이터에서 신난 로빈이"},
    )
    assert res.status_code == 201
    session = res.json()
    sid = session["id"]
    assert session["vertical"] == "robin_4cut"
    assert session["current_version"] == 1
    assert len(session["versions"]) == 1
    assert session["latest_output_url"] is not None

    # Fetch stored PNG output
    media_path = session["latest_output_url"].replace("http://testserver", "")
    media_res = client.get(media_path)
    assert media_res.status_code == 200
    assert media_res.headers["content-type"] == "image/png"
    assert media_res.content.startswith(b"\x89PNG")

    # 2. Text edit feedback ($0)
    res2 = client.post(
        f"/api/sessions/{sid}/feedback",
        json={"feedback": "1번 컷 문구를 '미끄럼틀 씽씽!'으로 바꿔줘"},
    )
    assert res2.status_code == 200
    s2 = res2.json()
    assert s2["current_version"] == 2
    assert s2["versions"][-1]["feedback_kind"] == "text_edit"
    assert s2["versions"][-1]["spec"]["title"] == "미끄럼틀 씽씽!"

    # 3. Layout/panel feedback
    res3 = client.post(
        f"/api/sessions/{sid}/feedback",
        json={"feedback": "1×4 세로로 바꿔줘"},
    )
    assert res3.status_code == 200
    s3 = res3.json()
    assert s3["current_version"] == 3
    assert s3["versions"][-1]["feedback_kind"] == "regen_panel"
    assert s3["versions"][-1]["spec"]["layout"] == "1x4"

    # 4. Reset via Korean feedback
    res4 = client.post(
        f"/api/sessions/{sid}/feedback",
        json={"feedback": "초기화해줘"},
    )
    assert res4.status_code == 200
    assert res4.json()["current_version"] == 0
    assert res4.json()["versions"] == []


def test_list_sessions_filters_by_vertical_and_handles_explicit_reset():
    client = _client()
    r1 = client.post("/api/sessions", json={"vertical": "robin_4cut", "prompt": "로빈네컷 테스트"})
    r2 = client.post("/api/sessions", json={"vertical": "card_news", "prompt": "카드뉴스 테스트"})
    r3 = client.post("/api/sessions", json={"vertical": "cinematic", "prompt": "시네마틱 테스트"})
    assert r1.status_code == r2.status_code == r3.status_code == 201

    all_items = client.get("/api/sessions").json()
    assert len(all_items) == 3

    only_cards = client.get("/api/sessions?vertical=card_news").json()
    assert len(only_cards) == 1
    assert only_cards[0]["vertical"] == "card_news"

    # Toggle stylize & swap music
    card_id = r2.json()["id"]
    toggled = client.post(
        f"/api/sessions/{card_id}/feedback", json={"feedback": "일러스트 스타일로 토글해줘"}
    ).json()
    assert toggled["versions"][-1]["feedback_kind"] == "toggle_stylize"
    assert toggled["versions"][-1]["spec"]["stylized"] is True

    cine_id = r3.json()["id"]
    music = client.post(
        f"/api/sessions/{cine_id}/feedback", json={"feedback": "배경음악 잔잔하게 바꿔줘"}
    ).json()
    assert music["versions"][-1]["feedback_kind"] == "swap_music"
    assert music["versions"][-1]["spec"]["music_variant"] == 1

    # Explicit /reset endpoint
    reset_res = client.post(f"/api/sessions/{card_id}/reset")
    assert reset_res.status_code == 200
    assert reset_res.json()["current_version"] == 0


def test_session_error_cases():
    client = _client()
    assert client.get("/api/sessions/nonexistent").status_code == 404
    assert client.post("/api/sessions/nonexistent/reset").status_code == 404
    assert client.get("/api/outputs/does/not/exist.png").status_code == 404
    assert (
        client.post("/api/sessions", json={"vertical": "robin_4cut", "prompt": "   "}).status_code
        == 422
    )
