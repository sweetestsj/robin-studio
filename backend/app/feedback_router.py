"""Shared Korean feedback router classifying follow-up requests into typed actions."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

FeedbackKind = Literal[
    "text_edit",
    "swap_photo",
    "swap_music",
    "toggle_stylize",
    "regen_panel",
    "regen_all",
    "reset",
]

_QUOTED_RE = re.compile(r"['\"“”‘’]([^'\"“”‘’]+)['\"“”‘’]")
_PANEL_RE = re.compile(
    r"(?:([1-4])\s*(?:번\s*)?(?:컷|패널|칸|번째|사진|슬롯)|(?:panel|slot|#)\s*([1-4]))",
    re.IGNORECASE,
)

_RESET_KEYWORDS = ("초기화", "리셋", "처음부터", "reset")
_MUSIC_KEYWORDS = ("음악", "배경음", "노래", "bgm", "멜로디", "잔잔하게", "신나게", "경쾌하게")
_STYLIZE_KEYWORDS = ("일러스트", "스타일", "토글", "원본", "그림체", "실사", "만화풍", "stylize")
_PHOTO_KEYWORDS = ("다른 사진", "사진 바", "사진 교", "사진으로", "사진 변경", "사진 몇 장", "swap photo")
_TEXT_KEYWORDS = ("문구", "자막", "캡션", "제목", "타이틀", "글씨", "글자", "텍스트", "오타", "날짜")
_REGEN_ALL_KEYWORDS = ("전체 다시", "전부 다시", "다 다시", "새로 만들어", "다시 만들어", "regen all")
_REGEN_PANEL_KEYWORDS = ("다시 그려", "컷 다시", "패널 다시", "1x4", "1×4", "2x2", "2×2", "세로로", "가로로")


@dataclass(frozen=True)
class FeedbackDecision:
    """Structured result of classifying a Korean follow-up feedback string."""

    kind: FeedbackKind
    panel_index: int | None = None  # 1..4 when a specific cut is referenced
    layout: Literal["2x2", "1x4"] | None = None
    quoted_text: str | None = None

    @property
    def is_zero_cost(self) -> bool:
        """True when the edit only requires deterministic re-compositing ($0)."""
        return self.kind in ("text_edit", "reset")


def classify_feedback(feedback: str) -> FeedbackDecision:
    """Classify Korean (or English) iterative feedback into a deterministic `FeedbackDecision`."""
    raw = feedback.strip()
    lowered = raw.lower()

    quoted_match = _QUOTED_RE.search(raw)
    quoted_text = quoted_match.group(1).strip() if quoted_match else None

    panel_match = _PANEL_RE.search(raw)
    panel_index = int(panel_match.group(1) or panel_match.group(2)) if panel_match else None

    layout: Literal["2x2", "1x4"] | None = None
    if any(tok in lowered for tok in ("1x4", "1×4", "세로로", "세로 4컷")):
        layout = "1x4"
    elif any(tok in lowered for tok in ("2x2", "2×2", "네모", "격자")):
        layout = "2x2"

    # Priority order: explicit reset -> text_edit (instant $0) -> music -> stylize -> photo -> panel/layout -> regen_all
    if any(k in lowered for k in _RESET_KEYWORDS):
        return FeedbackDecision(kind="reset")

    if any(k in lowered for k in _TEXT_KEYWORDS):
        return FeedbackDecision(
            kind="text_edit",
            panel_index=panel_index,
            layout=layout,
            quoted_text=quoted_text,
        )

    if any(k in lowered for k in _MUSIC_KEYWORDS):
        return FeedbackDecision(kind="swap_music")

    if any(k in lowered for k in _STYLIZE_KEYWORDS):
        return FeedbackDecision(kind="toggle_stylize")

    if any(k in lowered for k in _PHOTO_KEYWORDS):
        return FeedbackDecision(kind="swap_photo", panel_index=panel_index)

    if any(k in lowered for k in _REGEN_ALL_KEYWORDS):
        return FeedbackDecision(kind="regen_all", layout=layout)

    if panel_index is not None or layout is not None or any(k in lowered for k in _REGEN_PANEL_KEYWORDS):
        return FeedbackDecision(
            kind="regen_panel",
            panel_index=panel_index,
            layout=layout,
            quoted_text=quoted_text,
        )

    if quoted_text:
        return FeedbackDecision(kind="text_edit", quoted_text=quoted_text)

    return FeedbackDecision(kind="regen_all")
