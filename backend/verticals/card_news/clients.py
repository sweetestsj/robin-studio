"""Copywriter and photo-stylizer protocols & implementations for 카드뉴스."""
from __future__ import annotations

import io
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

import httpx
from PIL import Image, ImageEnhance, ImageFilter, ImageOps


@dataclass(frozen=True)
class CardCopy:
    """Deterministic Korean copy rendered onto the 1080x1350 SNS card."""

    badge: str
    headline: str
    subtext: str
    date_label: str


class CardCopyWriter(Protocol):
    def write_copy(self, prompt: str, *, tags: list[str] | None = None) -> CardCopy: ...


class PhotoStylizer(Protocol):
    def stylize(self, photo_bytes: bytes) -> bytes: ...


class FallbackCardCopyWriter:
    """Deterministic Korean SNS copywriter for offline/dev/hermetic tests."""

    def write_copy(self, prompt: str, *, tags: list[str] | None = None) -> CardCopy:
        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
        clean = prompt.strip() or "로빈이의 반짝이는 오늘"
        headline = clean if len(clean) <= 26 else clean[:25] + "…"
        tag_str = " · ".join(f"#{t}" for t in (tags or [])[:3])
        subtext = tag_str or "오늘도 예쁘게 자라는 로빈이의 기록"
        return CardCopy(
            badge="로빈의 하루",
            headline=headline,
            subtext=subtext,
            date_label=today,
        )


class GeminiCardCopyWriter:
    """Gemini REST client generating warm Korean SNS card copy."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str,
        *,
        model: str = "gemini-flash-latest",
        timeout: float = 30.0,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout

    def write_copy(self, prompt: str, *, tags: list[str] | None = None) -> CardCopy:
        from app.gemini_http import gemini_base_url, gemini_headers

        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
        instruction = (
            "Write warm, concise Korean SNS card copy for a family memory card about 로빈 (Robin). "
            "Return ONLY valid JSON with:\n"
            '- "badge": short Korean badge label (<= 8 chars, e.g. "로빈의 하루")\n'
            '- "headline": emotional Korean headline (<= 24 chars)\n'
            '- "subtext": short Korean subtitle (<= 40 chars)\n'
            f"Prompt: {prompt}\n"
            f"Photo tags: {', '.join(tags or [])}"
        )
        url = f"{gemini_base_url(self._api_key)}/{self._model}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": instruction}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        }
        resp = httpx.post(
            url, headers=gemini_headers(self._api_key), json=payload, timeout=self._timeout
        )
        resp.raise_for_status()
        parsed = json.loads(resp.json()["candidates"][0]["content"]["parts"][0]["text"])
        return CardCopy(
            badge=str(parsed.get("badge", "로빈의 하루")).strip() or "로빈의 하루",
            headline=str(parsed.get("headline", prompt[:24])).strip() or prompt[:24],
            subtext=str(parsed.get("subtext", "")).strip(),
            date_label=today,
        )


class SoftPastelStylizer:
    """Deterministic Pillow soft pastel storybook stylizer (zero AI text, fast & hermetic)."""

    def stylize(self, photo_bytes: bytes) -> bytes:
        with Image.open(io.BytesIO(photo_bytes)) as img:
            rgb = ImageOps.exif_transpose(img).convert("RGB")
            # Gentle painterly smoothing + warm pastel tint + subtle color lift
            smooth = rgb.filter(ImageFilter.SMOOTH_MORE).filter(ImageFilter.GaussianBlur(radius=1.2))
            blended = Image.blend(rgb, smooth, alpha=0.55)
            warm_tint = Image.new("RGB", rgb.size, (255, 240, 232))
            pastel = Image.blend(blended, warm_tint, alpha=0.14)
            pastel = ImageEnhance.Color(pastel).enhance(1.12)
            pastel = ImageEnhance.Brightness(pastel).enhance(1.04)
            pastel = ImageEnhance.Contrast(pastel).enhance(0.95)
            buf = io.BytesIO()
            pastel.save(buf, format="JPEG", quality=92)
            return buf.getvalue()
