"""Multimodal visual photo curator for 로빈네컷 (인생네컷 pure 4-photo curation)."""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

import httpx


@dataclass(frozen=True)
class PhotoCurationResult:
    """Selected candidate indices (0-based, up to 4) + concise booth title."""

    selected_indices: list[int] = field(default_factory=list)
    title: str = "로빈네컷"
    date_label: str = ""


class PhotoCurator(Protocol):
    def curate(
        self,
        prompt: str,
        *,
        candidate_photos: list[bytes],
        candidate_metadata: list[dict[str, object]],
        max_photos: int = 4,
        language: str = "ko",
    ) -> PhotoCurationResult: ...


class FallbackPhotoCurator:
    """Deterministic curator for offline/dev/hermetic tests."""

    def curate(
        self,
        prompt: str,
        *,
        candidate_photos: list[bytes],
        candidate_metadata: list[dict[str, object]],
        max_photos: int = 4,
        language: str = "ko",
    ) -> PhotoCurationResult:
        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
        clean = prompt.strip()
        default_title = "ROBIN 4-CUT" if language == "en" else "로빈네컷"
        title = (clean[:20] if clean else default_title)
        count = min(len(candidate_photos), max_photos)
        return PhotoCurationResult(
            selected_indices=list(range(count)),
            title=title,
            date_label=today,
        )


class GeminiPhotoCurator:
    """Gemini multimodal curator picking the 2–4 best, distinct, theme-matching real Robin photos."""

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

    def curate(
        self,
        prompt: str,
        *,
        candidate_photos: list[bytes],
        candidate_metadata: list[dict[str, object]],
        max_photos: int = 4,
        language: str = "ko",
    ) -> PhotoCurationResult:
        from app.gemini_http import gemini_base_url, gemini_headers

        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
        is_en = language == "en"
        attached = candidate_photos[:8]
        catalog_lines = [
            f"  - Candidate {idx}: caption={meta.get('caption') or ''}, tags={meta.get('tags') or []}, mood={meta.get('mood') or 'unknown'}, date={meta.get('taken_at') or 'unknown'}"
            for idx, meta in enumerate(candidate_metadata[: len(attached)], start=1)
        ]
        title_spec = (
            '- "title": short catchy English booth title (<= 22 chars, e.g. "ROBIN\'S YUMMY DAY")'
            if is_en
            else '- "title": short catchy Korean booth title (<= 14 chars, e.g. "로빈이의 먹방 모음")'
        )
        instruction = (
            "You are curating a Korean 인생네컷 (4-cut real-photo booth print) of a child named 로빈 (Robin).\n"
            "There is NO storytelling or cartoon — your job is pure photo curation.\n\n"
            f"CANDIDATE PHOTOS (attached in order 1..{len(attached)}):\n"
            + "\n".join(catalog_lines)
            + "\n\nCURATION RULES:\n"
            f"1. Visually inspect EVERY attached photo and select up to {max_photos} BEST photos that genuinely match the user's theme (location, activity, objects, emotion).\n"
            "2. Prioritize clear faces, open eyes, adorable expressions, and distinct angles/poses (avoid near-duplicate burst shots).\n"
            "3. STRICT RELEVANCE: Do NOT pad with off-topic photos (e.g., never include a 100-day/백일 banquet photo for an eating/park/playground theme!). "
            "If only 2 or 3 photos genuinely match, return ONLY those 2 or 3 indices; if 0 or 1 match, return ONLY those.\n"
            "4. RECENCY TIE-BREAKER: When two candidates fit the theme equally well, prefer the photo with the more recent `date` "
            "(unless the user explicitly asks for a newborn/baby/throwback era).\n"
            "Return ONLY valid JSON with:\n"
            f'- "selected_indices": array of 1-based candidate numbers (0 to {max_photos} distinct integers, ordered for best visual flow)\n'
            f"{title_spec}\n"
            f"User theme: {prompt}"
        )

        parts: list[dict] = [{"text": instruction}]
        for photo_bytes in attached:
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

        clean_indices: list[int] = []
        for raw_i in parsed.get("selected_indices") or []:
            try:
                idx0 = int(raw_i) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= idx0 < len(attached) and idx0 not in clean_indices:
                clean_indices.append(idx0)
            if len(clean_indices) >= max_photos:
                break

        default_title = "ROBIN 4-CUT" if is_en else "로빈네컷"
        title = str(parsed.get("title") or "").strip() or default_title
        return PhotoCurationResult(
            selected_indices=clean_indices,
            title=title,
            date_label=today,
        )
