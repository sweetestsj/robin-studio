"""Hermetic unit tests for the Shared Korean Feedback Router."""
from __future__ import annotations

import pytest

from app.feedback_router import classify_feedback


@pytest.mark.parametrize(
    ("text", "expected_kind"),
    [
        ("1번 컷 문구를 '신나는 하루!'로 바꿔줘", "text_edit"),
        ("제목 오타 수정해줘", "text_edit"),
        ("자막 좀 더 짧게 바꿔줘", "text_edit"),
        ("다른 사진으로 바꿔줘", "swap_photo"),
        ("사진 몇 장 교체해줘", "swap_photo"),
        ("배경음악 더 잔잔하게 바꿔줘", "swap_music"),
        ("BGM 신나게 바꿔줘", "swap_music"),
        ("일러스트 스타일로 토글해줘", "toggle_stylize"),
        ("원본 사진으로 바꿔줘", "toggle_stylize"),
        ("3번 컷 다시 그려줘", "regen_panel"),
        ("1×4 세로로 바꿔줘", "regen_panel"),
        ("전체 다시 만들어줘", "regen_all"),
        ("완전 다른 느낌으로 부탁해", "regen_all"),
        ("초기화해줘", "reset"),
        ("처음부터 다시 할래", "reset"),
    ],
)
def test_classify_korean_feedback_kinds(text: str, expected_kind: str):
    decision = classify_feedback(text)
    assert decision.kind == expected_kind


def test_extracts_quoted_text_panel_and_layout_hints():
    d_text = classify_feedback("2번 컷 문구를 '딸기 최고!'로 고쳐줘")
    assert d_text.kind == "text_edit"
    assert d_text.is_zero_cost is True
    assert d_text.panel_index == 2
    assert d_text.quoted_text == "딸기 최고!"

    d_layout = classify_feedback("1×4 세로로 바꿔줘")
    assert d_layout.kind == "regen_panel"
    assert d_layout.layout == "1x4"
    assert d_layout.is_zero_cost is False
