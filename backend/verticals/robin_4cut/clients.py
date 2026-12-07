"""Generator protocols, Gemini REST client, and deterministic pastel fallback for 로빈네컷."""
from __future__ import annotations

import base64
import io
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

import httpx
from PIL import Image, ImageDraw

from .character_sheet import build_2x2_grid_prompt, build_single_panel_prompt


@dataclass(frozen=True)
class FourCutScript:
    """4-panel Korean captions, English text-free visual prompts, and observed character continuity."""

    date_label: str
    captions: list[str]
    panel_prompts: list[str]
    character_continuity: str = ""


class FourCutGenerator(Protocol):
    def plan_script(
        self,
        prompt: str,
        *,
        real_photos: list[bytes] | None = None,
        real_slots: list[int] | None = None,
    ) -> FourCutScript: ...

    def generate_grid_2x2(
        self,
        panel_prompts: list[str],
        *,
        prop_descriptions: list[str] | None = None,
        prop_refs: list[bytes] | None = None,
        style_id: str = "pastel",
        character_continuity: str | None = None,
    ) -> bytes: ...

    def generate_single_panel(
        self,
        panel_prompt: str,
        *,
        prop_descriptions: list[str] | None = None,
        prop_refs: list[bytes] | None = None,
        style_id: str = "pastel",
        character_continuity: str | None = None,
    ) -> bytes: ...


class FallbackPastelGenerator:
    """Deterministic text-free pastel 4-cut generator for offline/dev/hermetic tests."""

    _PALETTES = (
        ((255, 236, 241), (255, 198, 213), (255, 224, 150)),
        ((232, 246, 243), (186, 228, 218), (255, 206, 178)),
        ((255, 245, 225), (255, 214, 165), (202, 224, 255)),
        ((241, 236, 255), (213, 198, 255), (255, 210, 220)),
    )

    def plan_script(
        self,
        prompt: str,
        *,
        real_photos: list[bytes] | None = None,
        real_slots: list[int] | None = None,
    ) -> FourCutScript:
        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
        clean = prompt.strip() or "로빈이의 즐거운 하루"
        short = clean[:18]
        captions = [
            f"{short} 시작!",
            "반짝반짝 신나는 순간",
            "까르르 웃음꽃이 활짝",
            "오늘도 행복한 로빈이",
        ]
        panel_prompts = [
            f"Robin starting the adventure: {clean}, warm morning sunlight",
            f"Robin happily playing and discovering details of: {clean}",
            f"Robin laughing brightly with rosy cheeks during: {clean}",
            f"Robin cozy and smiling warmly at the end of: {clean}",
        ]
        return FourCutScript(date_label=today, captions=captions, panel_prompts=panel_prompts)

    def _draw_panel(self, size: int, palette_idx: int, seed_offset: int = 0) -> Image.Image:
        bg, accent, sun = self._PALETTES[(palette_idx + seed_offset) % len(self._PALETTES)]
        img = Image.new("RGB", (size, size), bg)
        draw = ImageDraw.Draw(img)

        # Soft pastel hills
        draw.ellipse([-size // 4, int(size * 0.65), int(size * 0.75), int(size * 1.25)], fill=accent)
        draw.ellipse([int(size * 0.35), int(size * 0.7), int(size * 1.25), int(size * 1.3)], fill=accent)

        # Warm sun / cloud accents (purely visual, zero text)
        r = size // 9
        draw.ellipse([size - 2 * r, r // 2, size - r // 2, 2 * r], fill=sun)

        # Cute chibi Robin silhouette (head + blush + smile)
        cx, cy = size // 2, int(size * 0.52)
        hr = int(size * 0.19)
        # Hair bob
        draw.ellipse([cx - hr - 8, cy - hr - 10, cx + hr + 8, cy + hr + 6], fill=(118, 82, 66))
        # Face
        draw.ellipse([cx - hr, cy - hr + 6, cx + hr, cy + hr + 4], fill=(255, 229, 210))
        # Eyes
        er = max(4, size // 50)
        draw.ellipse([cx - hr // 2 - er, cy - er, cx - hr // 2 + er, cy + er], fill=(64, 44, 44))
        draw.ellipse([cx + hr // 2 - er, cy - er, cx + hr // 2 + er, cy + er], fill=(64, 44, 44))
        # Rosy cheeks
        cr = max(6, size // 34)
        draw.ellipse([cx - int(hr * 0.7), cy + 6, cx - int(hr * 0.7) + 2 * cr, cy + 6 + cr], fill=(255, 173, 190))
        draw.ellipse([cx + int(hr * 0.35), cy + 6, cx + int(hr * 0.35) + 2 * cr, cy + 6 + cr], fill=(255, 173, 190))
        # Smile arc
        draw.arc([cx - 16, cy + 8, cx + 16, cy + 32], start=15, end=165, fill=(90, 59, 59), width=3)
        # Cozy pastel yellow sweater
        draw.rounded_rectangle(
            [cx - hr, cy + hr, cx + hr, cy + int(hr * 1.9)],
            radius=20,
            fill=(255, 232, 163),
        )
        return img

    def generate_grid_2x2(
        self,
        panel_prompts: list[str],
        *,
        prop_descriptions: list[str] | None = None,
        prop_refs: list[bytes] | None = None,
        style_id: str = "pastel",
        character_continuity: str | None = None,
    ) -> bytes:
        # Validate prompt builder works with locked character sheet & style
        _ = build_2x2_grid_prompt(
            panel_prompts,
            prop_descriptions=prop_descriptions,
            style_id=style_id,
            character_continuity=character_continuity,
        )
        tile = 480
        grid = Image.new("RGB", (tile * 2, tile * 2), (255, 255, 255))
        positions = [(0, 0), (tile, 0), (0, tile), (tile, tile)]
        for idx, (px, py) in enumerate(positions):
            grid.paste(self._draw_panel(tile, idx), (px, py))
        buf = io.BytesIO()
        grid.save(buf, format="PNG")
        return buf.getvalue()

    def generate_single_panel(
        self,
        panel_prompt: str,
        *,
        prop_descriptions: list[str] | None = None,
        prop_refs: list[bytes] | None = None,
        style_id: str = "pastel",
        character_continuity: str | None = None,
    ) -> bytes:
        _ = build_single_panel_prompt(
            panel_prompt,
            prop_descriptions=prop_descriptions,
            style_id=style_id,
            character_continuity=character_continuity,
        )
        seed = sum(ord(ch) for ch in panel_prompt) % 4
        panel = self._draw_panel(480, seed, seed_offset=1)
        buf = io.BytesIO()
        panel.save(buf, format="PNG")
        return buf.getvalue()


class GeminiFourCutGenerator:
    """Gemini API client for photo-grounded 4-cut Korean script planning + text-free 2x2 art."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str,
        *,
        text_model: str = "gemini-3.5-flash",
        image_model: str = "gemini-3.1-flash-image",
        timeout: float = 45.0,
    ) -> None:
        self._api_key = api_key
        self._text_model = text_model
        self._image_model = image_model
        self._timeout = timeout

    def plan_script(
        self,
        prompt: str,
        *,
        real_photos: list[bytes] | None = None,
        real_slots: list[int] | None = None,
    ) -> FourCutScript:
        from app.gemini_http import gemini_base_url, gemini_headers

        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
        slots = [s + 1 for s in (real_slots or [])]
        if real_photos and slots:
            photo_guidance = (
                f"\nCRITICAL STORYTELLING RULE: The {len(real_photos)} attached real photo(s) of Robin (로빈) "
                f"will be placed DIRECTLY into panel(s) {slots} as the real-life payoff/punchline.\n"
                "1. Observe Robin's ACTUAL age (infant/baby vs toddler), hairstyle, clothing, and real situation in the attached photo(s).\n"
                f"2. For real-photo panel(s) {slots}, write witty, heartwarming Korean captions that truthfully match what is visible in the photo.\n"
                f"3. For the CARTOON panels (all panels NOT in {slots}), invent COMPLETELY NEW, funny/cute story moments (기-승-전) "
                "with varied camera angles (e.g., exaggerated close-up, funny anticipation, playful setup) that build up to the real photo payoff! "
                "NEVER describe a cartoon panel that merely repeats or traces the same scene/pose as the real photo.\n"
                "4. Keep Robin's EXACT SAME age, hairstyle, and outfit across EVERY cartoon panel.\n"
            )
        else:
            photo_guidance = ""

        instruction = (
            "You are planning a warm, cute, cohesive Korean 4-cut family comic (기승전결) about a child named 로빈 (Robin). "
            f"{photo_guidance}"
            "Return ONLY valid JSON with:\n"
            '- "character_continuity": concise English description of Robin\'s exact age, hairstyle, and single consistent outfit to keep identical across all panels\n'
            '- "captions": array of 4 short, heartwarming Korean handwritten captions (<= 18 chars each, natural spoken Korean)\n'
            '- "panel_prompts": array of 4 English visual scene descriptions (NO text/speech bubbles, consistent outfit & age)\n'
            f"User request: {prompt}"
        )

        parts: list[dict] = [{"text": instruction}]
        for photo_bytes in (real_photos or [])[:3]:
            parts.append(
                {
                    "inlineData": {
                        "mimeType": "image/jpeg",
                        "data": base64.b64encode(photo_bytes).decode("ascii"),
                    }
                }
            )

        url = f"{gemini_base_url(self._api_key)}/{self._text_model}:generateContent"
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
        captions = [str(c).strip() for c in parsed.get("captions", [])][:4]
        panel_prompts = [str(p).strip() for p in parsed.get("panel_prompts", [])][:4]
        continuity = str(parsed.get("character_continuity", "")).strip()
        while len(captions) < 4:
            captions.append("행복한 로빈이")
        while len(panel_prompts) < 4:
            panel_prompts.append(f"Robin smiling warmly during {prompt}")
        return FourCutScript(
            date_label=today,
            captions=captions,
            panel_prompts=panel_prompts,
            character_continuity=continuity,
        )

    def _call_image_model(self, prompt_text: str, prop_refs: list[bytes] | None) -> bytes:
        from app.gemini_http import gemini_base_url, gemini_headers

        parts: list[dict] = [{"text": prompt_text}]
        for ref_bytes in (prop_refs or [])[:2]:
            parts.append(
                {
                    "inlineData": {
                        "mimeType": "image/jpeg",
                        "data": base64.b64encode(ref_bytes).decode("ascii"),
                    }
                }
            )
        url = f"{gemini_base_url(self._api_key)}/{self._image_model}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
        }
        resp = httpx.post(
            url, headers=gemini_headers(self._api_key), json=payload, timeout=max(90.0, self._timeout)
        )
        resp.raise_for_status()
        for part in resp.json()["candidates"][0]["content"]["parts"]:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"])
        raise RuntimeError("Gemini image model returned no image data")

    def generate_grid_2x2(
        self,
        panel_prompts: list[str],
        *,
        prop_descriptions: list[str] | None = None,
        prop_refs: list[bytes] | None = None,
        style_id: str = "pastel",
        character_continuity: str | None = None,
    ) -> bytes:
        full_prompt = build_2x2_grid_prompt(
            panel_prompts,
            prop_descriptions=prop_descriptions,
            has_reference_photos=bool(prop_refs),
            style_id=style_id,
            character_continuity=character_continuity,
        )
        return self._call_image_model(full_prompt, prop_refs)

    def generate_single_panel(
        self,
        panel_prompt: str,
        *,
        prop_descriptions: list[str] | None = None,
        prop_refs: list[bytes] | None = None,
        style_id: str = "pastel",
        character_continuity: str | None = None,
    ) -> bytes:
        full_prompt = build_single_panel_prompt(
            panel_prompt,
            prop_descriptions=prop_descriptions,
            has_reference_photos=bool(prop_refs),
            style_id=style_id,
            character_continuity=character_continuity,
        )
        return self._call_image_model(full_prompt, prop_refs)
