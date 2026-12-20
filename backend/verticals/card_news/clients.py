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
    """Deterministic Korean/English copy rendered onto the 1080x1350 SNS card."""

    badge: str
    headline: str
    subtext: str
    date_label: str
    # None = writer did not perform shortlist selection; -1 = writer rejected all candidates; >=0 = chosen 0-based index
    selected_photo_index: int | None = None


class CardCopyWriter(Protocol):
    def write_copy(
        self,
        prompt: str,
        *,
        tags: list[str] | None = None,
        candidate_photos: list[bytes] | None = None,
        candidate_metadata: list[dict[str, object]] | None = None,
        language: str = "ko",
    ) -> CardCopy: ...


class PhotoStylizer(Protocol):
    def stylize(self, photo_bytes: bytes) -> bytes: ...


class FallbackCardCopyWriter:
    """Deterministic Korean/English SNS copywriter for offline/dev/hermetic tests."""

    def write_copy(
        self,
        prompt: str,
        *,
        tags: list[str] | None = None,
        candidate_photos: list[bytes] | None = None,
        candidate_metadata: list[dict[str, object]] | None = None,
        language: str = "ko",
    ) -> CardCopy:
        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
        is_en = language == "en"
        clean = prompt.strip() or ("Robin's sparkling day" if is_en else "로빈이의 반짝이는 오늘")
        headline = clean if len(clean) <= 26 else clean[:25] + "…"
        tag_str = " · ".join(f"#{t}" for t in (tags or [])[:3])
        subtext = tag_str or ("Growing happily every day" if is_en else "오늘도 예쁘게 자라는 로빈이의 기록")
        return CardCopy(
            badge="ROBIN'S DAY" if is_en else "로빈의 하루",
            headline=headline,
            subtext=subtext,
            date_label=today,
        )


class GeminiCardCopyWriter:
    """Gemini REST client inspecting shortlist photos, enforcing relevance gate, and writing warm SNS card copy."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str,
        *,
        model: str = "gemini-3.5-flash",
        timeout: float = 30.0,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout

    def write_copy(
        self,
        prompt: str,
        *,
        tags: list[str] | None = None,
        candidate_photos: list[bytes] | None = None,
        candidate_metadata: list[dict[str, object]] | None = None,
        language: str = "ko",
    ) -> CardCopy:
        import base64
        from app.gemini_http import gemini_base_url, gemini_headers

        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
        is_en = language == "en"
        shortlist_mode = bool(candidate_photos and candidate_metadata)

        if shortlist_mode and candidate_photos and candidate_metadata:
            catalog_lines = [
                f"  - Candidate {idx}: tags={meta.get('tags') or []}, mood={meta.get('mood') or 'unknown'}, date={meta.get('taken_at') or 'unknown'}"
                for idx, meta in enumerate(candidate_metadata[: len(candidate_photos)], start=1)
            ]
            selection_guidance = (
                f"\nCANDIDATE REAL PHOTOS OF ROBIN (attached in order 1..{len(candidate_photos)}):\n"
                + "\n".join(catalog_lines)
                + "\n\nSTRICT PHOTO SELECTION & RELEVANCE GATE:\n"
                "1. Identify the prompt's core keywords: emotion, location, and activity/objects.\n"
                "2. Visually inspect EVERY attached candidate photo and pick the ONE candidate (1..N) that genuinely matches "
                "the prompt's emotion, location, or activity.\n"
                "3. REJECT irrelevant photos (e.g., never pick a 100-day/백일 banquet photo for a park, eating, or bicycle prompt!).\n"
                "4. If NONE of the candidates reasonably match the prompt, return \"selected_photo_index\": null.\n"
                "5. RECENCY TIE-BREAKER: When two candidates fit the prompt equally well, prefer the photo with the more recent `date` "
                "(unless the user explicitly asks for a newborn/baby/throwback era).\n"
            )
            json_extra = '- "selected_photo_index": 1-based integer of the best matching candidate (1..N), or null if NO candidate fits the prompt\n'
        else:
            selection_guidance = f"Photo tags: {', '.join(tags or [])}\n"
            json_extra = ""

        if is_en:
            lang_fields = (
                '- "badge": short English badge label (<= 14 chars, e.g. "ROBIN\'S DAY")\n'
                '- "headline": emotional English headline (<= 34 chars)\n'
                '- "subtext": short English subtitle (<= 55 chars)\n'
            )
        else:
            lang_fields = (
                '- "badge": short Korean badge label (<= 8 chars, e.g. "로빈의 하루")\n'
                '- "headline": emotional Korean headline (<= 24 chars)\n'
                '- "subtext": short Korean subtitle (<= 40 chars)\n'
            )

        instruction = (
            "Write warm, concise family memory SNS card copy about 로빈 (Robin) that truthfully matches the chosen photo.\n"
            f"{selection_guidance}"
            "Return ONLY valid JSON with:\n"
            f"{json_extra}{lang_fields}"
            f"Prompt: {prompt}"
        )

        parts: list[dict] = [{"text": instruction}]
        if shortlist_mode and candidate_photos:
            for photo_bytes in candidate_photos[:5]:
                parts.append(
                    {
                        "inlineData": {
                            "mimeType": "image/jpeg",
                            "data": base64.b64encode(photo_bytes).decode("ascii"),
                        }
                    }
                )

        url = f"{gemini_base_url(self._api_key)}/{self._model}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"responseMimeType": "application/json"},
        }
        resp = httpx.post(
            url, headers=gemini_headers(self._api_key), json=payload, timeout=self._timeout
        )
        resp.raise_for_status()
        parsed = json.loads(resp.json()["candidates"][0]["content"]["parts"][0]["text"])
        if isinstance(parsed, list):
            parsed = parsed[0] if parsed and isinstance(parsed[0], dict) else {}

        selected_idx: int | None = None
        if shortlist_mode and "selected_photo_index" in parsed:
            raw_sel = parsed.get("selected_photo_index")
            if raw_sel is None:
                selected_idx = -1
            else:
                try:
                    idx0 = int(raw_sel) - 1
                    selected_idx = idx0 if 0 <= idx0 < len(candidate_photos or []) else -1
                except (TypeError, ValueError):
                    selected_idx = -1

        default_badge = "ROBIN'S DAY" if is_en else "로빈의 하루"
        return CardCopy(
            badge=str(parsed.get("badge", default_badge)).strip() or default_badge,
            headline=str(parsed.get("headline", prompt[:24])).strip() or prompt[:24],
            subtext=str(parsed.get("subtext", "")).strip(),
            date_label=today,
            selected_photo_index=selected_idx,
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
