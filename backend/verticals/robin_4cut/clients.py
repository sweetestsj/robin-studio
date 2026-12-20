"""Generator protocols, Gemini REST client, and deterministic pastel fallback for 로빈네컷."""
from __future__ import annotations

import base64
import io
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

import httpx
from PIL import Image, ImageDraw

from .character_sheet import build_2x2_grid_prompt, build_single_panel_prompt


@dataclass(frozen=True)
class FourCutScript:
    """4-panel Korean captions, English text-free visual prompts, optional speech bubbles, and observed character continuity."""

    date_label: str
    captions: list[str]
    panel_prompts: list[str]
    character_continuity: str = ""
    selected_photo_indices: list[int] | None = None
    selected_slots: list[int] | None = None
    bubbles: list[str] = field(default_factory=lambda: ["", "", "", ""])


class FourCutGenerator(Protocol):
    def plan_script(
        self,
        prompt: str,
        *,
        real_photos: list[bytes] | None = None,
        real_slots: list[int] | None = None,
        candidate_metadata: list[dict[str, object]] | None = None,
        max_real_photos: int | None = None,
        language: str = "ko",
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
        candidate_metadata: list[dict[str, object]] | None = None,
        max_real_photos: int | None = None,
        language: str = "ko",
    ) -> FourCutScript:
        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
        clean = prompt.strip() or ("Robin's happy day" if language == "en" else "로빈이의 즐거운 하루")
        short = clean[:18]
        if language == "en":
            captions = [
                f"{short} begins!",
                "Sparkling fun moment",
                "Giggles all around",
                "Happy Robin today",
            ]
        else:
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
        candidate_metadata: list[dict[str, object]] | None = None,
        max_real_photos: int | None = None,
        language: str = "ko",
    ) -> FourCutScript:
        from app.gemini_http import gemini_base_url, gemini_headers

        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
        slots = [s + 1 for s in (real_slots or [])]
        shortlist_mode = bool(real_photos and candidate_metadata)
        max_pick = max(1, min(3, max_real_photos or len(slots) or 1))
        is_en = language == "en"
        caption_lang_spec = (
            "array of 4 punchy, witty, heartwarming English handwritten captions (<= 28 chars each, natural spoken diary/comic voice; NEVER use bland clichés like 'Happy day!' or 'So cute!')"
            if is_en
            else "array of 4 punchy, witty, heartwarming Korean handwritten captions (<= 18 chars each, natural spoken 인스타툰/육아일기 tone; NEVER use bland clichés like '오늘도 행복한 로빈이' or '즐거운 하루!')"
        )
        beat_craft_rules = (
            "COMEDY & STORYTELLING CRAFT (기-승-전-결):\n"
            "- Panel 1 (기 Setup): Clear cute goal/desire in a wide or medium establishing shot.\n"
            "- Panel 2 (승 Escalation): Exaggerated cute effort, focus, or real-photo midpoint moment.\n"
            "- Panel 3 (전 Twist/Climax): Unexpected funny turn, dramatic buildup, or adorable overreaction.\n"
            "- Panel 4 (결 Payoff): Witty punchline that reframes the ACTUAL expression & moment in the finale real photo!\n"
        )

        if shortlist_mode and real_photos and candidate_metadata:
            catalog_lines: list[str] = []
            for idx, meta in enumerate(candidate_metadata[: len(real_photos)], start=1):
                tags = meta.get("tags") or []
                mood = meta.get("mood") or "unknown"
                taken = meta.get("taken_at") or "unknown"
                catalog_lines.append(
                    f"  - Candidate {idx}: tags={tags}, mood={mood}, date={taken}"
                )
            catalog_text = "\n".join(catalog_lines)
            auto_count_hint = (
                f"PREFER 2 DISTINCT REAL PHOTOS (up to {max_pick}) whenever 2 candidates genuinely fit the story! "
                "Place 2 photos in alternating slots like [2, 4] (cartoon -> real -> cartoon -> real) so the comic feels rich with real Robin moments. "
                "Fall back to 1 photo in slot [4] only if just 1 candidate fits cleanly."
                if max_pick >= 2
                else f"Pick up to {max_pick} candidate(s) whose location, objects, or emotion genuinely fit the user's story."
            )
            photo_guidance = (
                f"\nCANDIDATE REAL PHOTOS OF ROBIN (attached in order 1..{len(real_photos)}):\n"
                f"{catalog_text}\n\n"
                "CRITICAL STORYTELLING & RELEVANCE GATE RULES:\n"
                "1. TIGHT STORY FIRST: All 4 panels (기-승-전-결) MUST form ONE tight, hilarious/heartwarming story strictly about the user's request. "
                "NEVER derail or pivot the story to match an unrelated photo (e.g., never switch a playground story into a 100-day party!).\n"
                f"2. SELECT ONLY RELEVANT PHOTO(S): Inspect each attached candidate photo. {auto_count_hint}\n"
                "   - REJECT any photo with a clashing setting or event (e.g., a 100-day/백일 banquet table during a playground or outdoor story).\n"
                "   - REACTION MATCH (Option A): If no photo matches the exact location, a close-up smiling/laughing/expressive photo of Robin "
                "with a simple or neutral background MAY be picked as a punchline/reaction panel ONLY if it blends seamlessly into the story.\n"
                "   - NO MATCHING PHOTO: If NONE of the candidates fit the story without an awkward mismatch, return "
                '"selected_photo_indices": [] and "selected_slots": [] so the app can politely inform the user to try another story instead of forcing an off-topic photo!\n'
                "   - RECENCY TIE-BREAKER: When two candidates match the story equally well, prefer the photo with the more recent `date` "
                "(unless the user explicitly asks for a newborn/baby/throwback era).\n"
                f"3. {beat_craft_rules}"
                "4. OUTFIT & AGE BRIDGE: Inspect the chosen real photo(s) carefully! Describe Robin's EXACT real age (e.g., '6-month-old baby' vs '18-month-old toddler' — NEVER age up a baby!), "
                "exact hairstyle, exact outfit/bib/hat, and dominant color palette in `character_continuity` and keep them 100% IDENTICAL across every cartoon panel so the real-photo reveal feels seamless.\n"
            )
            json_extra = (
                '- "selected_photo_indices": array of 1-based candidate numbers chosen (0 to '
                f"{max_pick} items, e.g. [1, 3], [2], or [])\n"
                '- "selected_slots": array of 1-based panel numbers (1..4) matching selected_photo_indices length (e.g. [2, 4], [4], or [])\n'
            )
        elif real_photos and slots:
            photo_guidance = (
                f"\nCRITICAL STORYTELLING RULE: The {len(real_photos)} attached real photo(s) of Robin (로빈) "
                f"will be placed DIRECTLY into panel(s) {slots} as the real-life payoff/punchline.\n"
                f"1. {beat_craft_rules}"
                "2. OUTFIT & AGE BRIDGE: Observe Robin's EXACT real age (infant/baby vs toddler — NEVER age up a baby!), hairstyle, exact clothing/bib/hat, and dominant colors in the attached photo(s) and keep them 100% identical across every cartoon panel.\n"
                f"3. For real-photo panel(s) {slots}, write a witty punchline caption that truthfully reframes what is visible in the photo.\n"
                f"4. For the CARTOON panels (all panels NOT in {slots}), invent COMPLETELY NEW, funny/cute story moments "
                "with varied camera angles (wide setup, dramatic close-up, comedic twist) that build up to the real photo payoff! "
                "NEVER describe a cartoon panel that repeats or traces the same scene/pose as the real photo.\n"
            )
            json_extra = ""
        else:
            photo_guidance = f"\n{beat_craft_rules}"
            json_extra = ""

        bubble_lang_spec = (
            'array of 4 strings: include a punchy 1–3 word English speech bubble (<= 12 chars, e.g. "Yum!", "Aha!", "Yay!", "Whoa!") on 1 or 2 panels (cartoon and/or real photo) where it amplifies the gag/emotion, and "" on the other panels (only leave all 4 "" for quiet/sleepy scenes)'
            if is_en
            else 'array of 4 strings: include a punchy 2–7 char Korean speech bubble (e.g. "냠냠!", "에잇!", "성공!", "헉!", "최고!") on 1 or 2 panels (cartoon and/or real photo) where it amplifies the gag/emotion, and "" on the other panels (only leave all 4 "" for quiet/sleepy scenes)'
        )

        instruction = (
            "You are planning a witty, heartwarming, cohesive 4-cut family comic (기승전결) about a child named 로빈 (Robin). "
            f"{photo_guidance}"
            "Return ONLY valid JSON with:\n"
            f"{json_extra}"
            '- "character_continuity": concise English description of Robin\'s EXACT observed age (months/years), hairstyle, exact outfit/accessories, and color palette from the chosen photo to keep 100% identical across all panels\n'
            f'- "captions": {caption_lang_spec}\n'
            f'- "bubbles": {bubble_lang_spec}\n'
            '- "panel_prompts": array of 4 English visual scene descriptions (NO text/speech bubbles drawn inside the art, varied camera angles, locked outfit & exact age)\n'
            f"User request: {prompt}"
        )

        max_attached = 5 if shortlist_mode else 3
        parts: list[dict] = [{"text": instruction}]
        for photo_bytes in (real_photos or [])[:max_attached]:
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
        raw_bubbles = parsed.get("bubbles") or []
        bubbles = [str(b).strip()[:14] if b else "" for b in raw_bubbles][:4]
        panel_prompts = [str(p).strip() for p in parsed.get("panel_prompts", [])][:4]
        continuity = str(parsed.get("character_continuity", "")).strip()
        while len(captions) < 4:
            captions.append("행복한 로빈이")
        while len(bubbles) < 4:
            bubbles.append("")
        while len(panel_prompts) < 4:
            panel_prompts.append(f"Robin smiling warmly during {prompt}")

        selected_photo_indices: list[int] | None = None
        selected_slots: list[int] | None = None
        if shortlist_mode and "selected_photo_indices" in parsed:
            raw_indices = parsed.get("selected_photo_indices") or []
            raw_slots = parsed.get("selected_slots") or []
            num_cands = len(real_photos or [])
            clean_indices: list[int] = []
            for raw_i in raw_indices:
                try:
                    idx0 = int(raw_i) - 1
                except (TypeError, ValueError):
                    continue
                if 0 <= idx0 < num_cands and idx0 not in clean_indices:
                    clean_indices.append(idx0)
                if len(clean_indices) >= max_pick:
                    break
            clean_slots: list[int] = []
            for raw_s in raw_slots:
                try:
                    slot0 = int(raw_s) - 1
                except (TypeError, ValueError):
                    continue
                if 0 <= slot0 < 4 and slot0 not in clean_slots:
                    clean_slots.append(slot0)
            fallback_slots = [3, 1, 0, 2]
            for fs in fallback_slots:
                if len(clean_slots) >= len(clean_indices):
                    break
                if fs not in clean_slots:
                    clean_slots.append(fs)
            selected_photo_indices = clean_indices
            selected_slots = clean_slots[: len(clean_indices)]

        return FourCutScript(
            date_label=today,
            captions=captions,
            panel_prompts=panel_prompts,
            character_continuity=continuity,
            selected_photo_indices=selected_photo_indices,
            selected_slots=selected_slots,
            bubbles=bubbles,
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
