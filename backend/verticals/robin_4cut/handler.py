"""Pluggable VerticalHandler for Vertical 1 — 로빈네컷 (Hybrid real Robin photos + pastel cartoon)."""
from __future__ import annotations

import base64
import copy
import io
import re
from typing import Any

from PIL import Image, ImageOps

from app.feedback_router import FeedbackDecision
from verticals.base import MediaType, VerticalContext, VerticalId, VerticalOutput

from .clients import FallbackPastelGenerator, FourCutGenerator
from .compositor import LayoutMode, composite_robin_4cut, split_2x2_grid

# Balanced visual slot placement for 1..3 real Robin photos inside the 4-cut story
_REAL_PHOTO_SLOTS: dict[int, tuple[int, ...]] = {
    1: (3,),          # Panel 4: heartwarming real-photo finale
    2: (1, 3),        # Panels 2 & 4: alternating cartoon -> real -> cartoon -> real
    3: (0, 1, 3),     # Panels 1, 2, 4: 3 real photos + 1 cartoon story bridge
}
_PHOTO_COUNT_RE = re.compile(r"사진\s*([1-3])\s*장")
_KEEP_PHOTO_RE = re.compile(
    r"사진\S*\s*(?:그대로|유지)|만화만\s*다시|스토리만\s*다시|keep\s+photo|redo\s+(?:comic|story)",
    re.IGNORECASE,
)


def _encode_panel(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _decode_panel(b64: str) -> Image.Image:
    with Image.open(io.BytesIO(base64.b64decode(b64))) as img:
        return img.convert("RGB").copy()


def _face_aware_panel(
    raw_bytes: bytes,
    face_bbox: dict[str, float] | None = None,
    size: tuple[int, int] = (540, 540),
) -> Image.Image:
    """Crop a real Vault photo to a panel with generous headroom so Robin's face is never clipped."""
    with Image.open(io.BytesIO(raw_bytes)) as img:
        rgb = ImageOps.exif_transpose(img).convert("RGB")
        w, h = rgb.size
        if not face_bbox:
            # Slightly high default centering (0.30) avoids cutting off heads in portrait shots
            return ImageOps.fit(rgb, size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.30))

        fx = max(0.0, min(1.0, float(face_bbox.get("x", 0.35))))
        fy = max(0.0, min(1.0, float(face_bbox.get("y", 0.25))))
        fw = max(0.05, min(1.0, float(face_bbox.get("w", 0.25))))
        fh = max(0.05, min(1.0, float(face_bbox.get("h", 0.25))))

        face_left = fx * w
        face_top = fy * h
        face_w = fw * w
        face_h = fh * h
        face_cx = face_left + face_w / 2.0
        face_cy = face_top + face_h / 2.0

        # Choose a gentle zoom side: zoom in smoothly if face is tiny in a wide shot, keep context otherwise
        min_dim = min(w, h)
        target_side = max(face_w, face_h) * 3.1
        side = int(round(max(min_dim * 0.62, min(float(min_dim), target_side))))
        side = max(1, min(side, w, h))

        # Place face in the upper-middle third (generous headroom above, activity/plate visible below)
        headroom = face_h * 0.60
        desired_top = min(face_top - headroom, face_cy - side * 0.38)
        desired_left = face_cx - side / 2.0

        left = int(round(max(0.0, min(float(w - side), desired_left))))
        top = int(round(max(0.0, min(float(h - side), desired_top))))

        # Final guarantee: if face_top is still above crop top, snap top up so forehead is never cut off
        if face_top < top:
            top = max(0, int(face_top - face_h * 0.25))

        cropped = rgb.crop((left, top, left + side, top + side))
        return cropped.resize(size, Image.Resampling.LANCZOS)


def _requested_real_photo_count(text: str, default_count: int = 1) -> int:
    m = _PHOTO_COUNT_RE.search(text)
    if m:
        return max(1, min(3, int(m.group(1))))
    return max(1, min(3, default_count))


class RobinFourCutHandler:
    """Implements Vertical 1 (`로빈네컷`) mixing 1–3 real Robin photos with pastel cartoon panels."""

    vertical_id: VerticalId = "robin_4cut"
    media_type: MediaType = "image/png"

    def __init__(
        self,
        generator: FourCutGenerator | None = None,
        vault=None,
        default_real_photos: int = 1,
    ) -> None:
        self._generator: FourCutGenerator = generator or FallbackPastelGenerator()
        self._vault = vault
        self._default_real_photos = max(1, min(3, default_real_photos))

    def _fetch_vault_photos(
        self,
        prompt: str,
        *,
        limit: int = 3,
        exclude_ids: set[int] | None = None,
    ) -> list[dict[str, Any]]:
        if self._vault is None:
            return []
        try:
            from verticals.vault_query import rerank_candidates_hybrid

            pool = self._vault.search(prompt, limit=max(limit * 6, 24), exclude_ids=exclude_ids)
            if not pool and exclude_ids:
                pool = self._vault.search(prompt, limit=max(limit * 6, 24))
            matches = rerank_candidates_hybrid(
                pool,
                prompt,
                top_k=limit,
                min_hours_apart=2.0,
                jitter=0.10 if exclude_ids is None else 0.0,
            )
        except Exception:
            return []

        photos: list[dict[str, Any]] = []
        for cand in matches[:limit]:
            try:
                raw = self._vault.load_image_bytes(cand)
                with Image.open(io.BytesIO(raw)) as img:
                    rgb = ImageOps.exif_transpose(img).convert("RGB")
                    rgb.thumbnail((512, 512), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    rgb.save(buf, format="JPEG", quality=82)
                    ref_jpeg = buf.getvalue()
                photos.append(
                    {
                        "asset_id": cand.asset_id,
                        "raw_bytes": raw,
                        "ref_jpeg": ref_jpeg,
                        "face_bbox": cand.face_bbox,
                        "tags": list(cand.tags[:5]),
                        "mood": cand.mood,
                        "taken_at": cand.taken_at.strftime("%Y-%m-%d") if cand.taken_at else None,
                    }
                )
            except Exception:
                continue
        return photos

    def _render(self, spec: dict[str, Any], context: VerticalContext) -> VerticalOutput:
        panels = [_decode_panel(b) for b in spec["panels_b64"]]
        layout: LayoutMode = "1x4" if spec.get("layout") == "1x4" else "2x2"
        png_bytes = composite_robin_4cut(
            panels,
            list(spec.get("captions", ["", "", "", ""])),
            layout=layout,
            header_text=str(spec.get("header_text", "로빈네컷")),
            date_label=str(spec.get("date_label", "")),
            bubbles=list(spec.get("bubbles", ["", "", "", ""])),
            bubble_sides=list(spec.get("bubble_sides", ["right", "left", "right", "left"])),
            fonts_dir=context.fonts_dir,
        )
        return VerticalOutput(spec=spec, media_bytes=png_bytes, media_type="image/png")

    def generate_draft(self, prompt: str, context: VerticalContext) -> VerticalOutput:
        from .character_sheet import DEFAULT_STYLE_ID, detect_style_from_text, get_style_preset

        raw_style = context.options.get("style") if context.options else None
        language = str(context.options.get("language", "ko")) if context.options else "ko"
        if language not in ("ko", "en"):
            language = "ko"
        detected = detect_style_from_text(prompt)
        preset = get_style_preset(str(raw_style) if raw_style else (detected or DEFAULT_STYLE_ID))

        # 1. Fetch a hybrid-ranked shortlist of diverse real Robin photos (location/object/emotion + variety)
        explicit_count = _PHOTO_COUNT_RE.search(prompt)
        desired_real = _requested_real_photo_count(prompt, default_count=self._default_real_photos)
        # Auto (1-2 photos) when user did not explicitly pin a photo count
        auto_max_real = desired_real if explicit_count else max(desired_real, 2)
        shortlist_limit = max(auto_max_real, 5)
        shortlist = self._fetch_vault_photos(prompt, limit=shortlist_limit)
        default_real_count = min(len(shortlist), desired_real, 3)
        default_slots = list(_REAL_PHOTO_SLOTS.get(default_real_count, ()))
        candidate_jpegs = [p["ref_jpeg"] for p in shortlist]
        candidate_meta = [
            {"tags": p["tags"], "mood": p.get("mood"), "taken_at": p.get("taken_at")}
            for p in shortlist
        ]

        # 2. Let the story writer inspect the shortlist, pick 1-2 relevant photo(s) (or [] if none fit), and write a tight arc
        import inspect

        plan_kwargs: dict[str, Any] = {
            "real_photos": candidate_jpegs or None,
            "real_slots": default_slots or None,
        }
        sig = inspect.signature(self._generator.plan_script)
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        if "candidate_metadata" in sig.parameters or has_var_kw:
            plan_kwargs["candidate_metadata"] = candidate_meta or None
            plan_kwargs["max_real_photos"] = auto_max_real
        if "language" in sig.parameters or has_var_kw:
            plan_kwargs["language"] = language

        script = self._generator.plan_script(prompt, **plan_kwargs)

        # 3. Resolve writer-selected photos (require >= 1 matching real Robin photo when Vault is connected)
        if script.selected_photo_indices is not None:
            chosen_photos = [
                shortlist[i] for i in script.selected_photo_indices if 0 <= i < len(shortlist)
            ]
            real_slots = list(script.selected_slots or [])[: len(chosen_photos)]
            if self._vault is not None and not chosen_photos:
                from verticals.base import NoMatchingPhotoError

                msg = (
                    "No matching Robin photo was found in your Vault for this story. Please try a different story!"
                    if language == "en"
                    else "이 스토리에 적절한 로빈이 사진이 없어요. 다른 스토리를 입력해 주세요!"
                )
                raise NoMatchingPhotoError(msg)
        else:
            chosen_photos = shortlist[:default_real_count]
            real_slots = default_slots[: len(chosen_photos)]

        # Pair chosen real photo with a second crisp face-anchor photo (preferring face_bbox present) for strong likeness
        chosen_ids = {int(p["asset_id"]) for p in chosen_photos}
        anchor_candidates = [p for p in shortlist if int(p["asset_id"]) not in chosen_ids]
        anchor_candidates.sort(key=lambda p: 0 if p.get("face_bbox") else 1)
        ref_source = list(chosen_photos)
        if len(ref_source) < 2 and anchor_candidates:
            ref_source.append(anchor_candidates[0])
        if not ref_source and shortlist:
            ref_source = shortlist[:1]
        ref_jpegs = [p["ref_jpeg"] for p in ref_source[:2]]
        ref_tags = list(dict.fromkeys(t for p in chosen_photos for t in p["tags"]))[:6]

        # 4. Generate matching cartoon panels locked to observed character age & outfit
        grid_bytes = self._generator.generate_grid_2x2(
            script.panel_prompts,
            prop_descriptions=ref_tags or None,
            prop_refs=ref_jpegs or None,
            style_id=preset.id,
            character_continuity=script.character_continuity or None,
        )
        panels = split_2x2_grid(grid_bytes)

        # 5. Place the writer-selected real Robin photos into their chosen slots & pick face-safe bubble corners
        real_asset_ids: list[int] = []
        bubble_sides = ["right", "left", "right", "left"]
        for slot_idx, photo in zip(real_slots, chosen_photos):
            panels[slot_idx] = _face_aware_panel(
                photo["raw_bytes"],
                face_bbox=photo["face_bbox"],
            )
            real_asset_ids.append(int(photo["asset_id"]))
            bbox = photo.get("face_bbox")
            if isinstance(bbox, dict):
                cx = float(bbox.get("x", 0.5)) + float(bbox.get("w", 0.0)) / 2.0
                bubble_sides[slot_idx] = "left" if cx > 0.5 else "right"

        spec: dict[str, Any] = {
            "vertical": self.vertical_id,
            "header_text": "ROBIN 4-CUT" if language == "en" else "로빈네컷",
            "language": language,
            "date_label": script.date_label,
            "layout": "2x2",
            "style": preset.id,
            "style_label": preset.label_ko,
            "character_continuity": script.character_continuity,
            "captions": list(script.captions),
            "bubbles": list(script.bubbles),
            "bubble_sides": bubble_sides,
            "panel_prompts": list(script.panel_prompts),
            "panels_b64": [_encode_panel(p) for p in panels],
            "ref_asset_ids": [int(p["asset_id"]) for p in ref_source[:2]],
            "real_photo_slots": real_slots,
            "real_asset_ids": real_asset_ids,
            "seen_asset_ids": list(real_asset_ids),
            "regen_count": 0,
        }
        return self._render(spec, context)

    def apply_feedback(
        self,
        prompt: str,
        prev_spec: dict[str, Any],
        feedback: str,
        decision: FeedbackDecision,
        context: VerticalContext,
    ) -> VerticalOutput:
        from .character_sheet import DEFAULT_STYLE_ID, detect_style_from_text, get_style_preset

        if not prev_spec or "panels_b64" not in prev_spec:
            return self.generate_draft(prompt, context)

        spec = copy.deepcopy(prev_spec)
        spec["last_feedback"] = feedback
        spec["last_feedback_kind"] = decision.kind
        current_style = str(spec.get("style", DEFAULT_STYLE_ID))
        requested_style = detect_style_from_text(feedback)

        if decision.kind == "text_edit":
            # Instant $0 deterministic re-composite without calling the image model!
            new_text = decision.quoted_text or feedback.strip()
            captions = list(spec.get("captions", ["", "", "", ""]))
            if decision.panel_index is not None and 1 <= decision.panel_index <= 4:
                captions[decision.panel_index - 1] = new_text
                spec["captions"] = captions
            elif "날짜" in feedback:
                spec["date_label"] = new_text
            elif "제목" in feedback or "헤더" in feedback:
                spec["header_text"] = new_text
            else:
                captions[0] = new_text
                spec["captions"] = captions
            if decision.layout:
                spec["layout"] = decision.layout
            return self._render(spec, context)

        if decision.kind == "swap_photo":
            # $0 swap of real Robin photo slot(s) with fresh Vault photos
            seen = set(int(i) for i in spec.get("seen_asset_ids", []) if i is not None)
            existing_slots = list(spec.get("real_photo_slots", []))
            if decision.panel_index is not None and 1 <= decision.panel_index <= 4:
                target_slots = [decision.panel_index - 1]
            elif existing_slots:
                target_slots = existing_slots
            else:
                target_slots = list(_REAL_PHOTO_SLOTS[_requested_real_photo_count(feedback, self._default_real_photos)])

            fresh_photos = self._fetch_vault_photos(
                prompt,
                limit=len(target_slots),
                exclude_ids=seen,
            )
            if fresh_photos:
                panels = [_decode_panel(b) for b in spec["panels_b64"]]
                new_ids: list[int] = []
                for slot_idx, photo in zip(target_slots, fresh_photos):
                    panels[slot_idx] = _face_aware_panel(
                        photo["raw_bytes"],
                        face_bbox=photo["face_bbox"],
                    )
                    aid = int(photo["asset_id"])
                    seen.add(aid)
                    new_ids.append(aid)
                spec["panels_b64"] = [_encode_panel(p) for p in panels]
                spec["real_photo_slots"] = sorted(set(existing_slots).union(target_slots))[:3]
                spec["real_asset_ids"] = new_ids
                spec["seen_asset_ids"] = sorted(seen)
            return self._render(spec, context)

        if decision.kind == "toggle_stylize" or (
            requested_style is not None and requested_style != current_style
        ):
            # Re-draw cartoon panels in the newly requested style while keeping existing real Robin photos!
            next_preset = get_style_preset(requested_style or current_style)
            vault_photos = self._fetch_vault_photos(prompt, limit=2)
            ref_jpegs = [p["ref_jpeg"] for p in vault_photos]
            ref_tags = list(dict.fromkeys(t for p in vault_photos for t in p["tags"]))[:6]
            grid_bytes = self._generator.generate_grid_2x2(
                list(spec.get("panel_prompts", [prompt] * 4)),
                prop_descriptions=ref_tags or None,
                prop_refs=ref_jpegs or None,
                style_id=next_preset.id,
            )
            new_panels = split_2x2_grid(grid_bytes)
            old_panels = [_decode_panel(b) for b in spec["panels_b64"]]
            for slot_idx in spec.get("real_photo_slots", []):
                if 0 <= slot_idx < 4:
                    new_panels[slot_idx] = old_panels[slot_idx]
            spec["panels_b64"] = [_encode_panel(p) for p in new_panels]
            spec["style"] = next_preset.id
            spec["style_label"] = next_preset.label_ko
            spec["regen_count"] = int(spec.get("regen_count", 0)) + 1
            return self._render(spec, context)

        if decision.kind == "regen_panel":
            if decision.layout:
                spec["layout"] = decision.layout
            active_style = requested_style or current_style
            if decision.panel_index is not None and 1 <= decision.panel_index <= 4:
                idx = decision.panel_index - 1
                panel_prompts = list(spec.get("panel_prompts", [prompt] * 4))
                updated_prompt = f"{panel_prompts[idx]}. Feedback: {feedback}"
                panel_prompts[idx] = updated_prompt
                vault_photos = self._fetch_vault_photos(prompt, limit=2)
                ref_jpegs = [p["ref_jpeg"] for p in vault_photos]
                ref_tags = list(dict.fromkeys(t for p in vault_photos for t in p["tags"]))[:6]
                new_panel_bytes = self._generator.generate_single_panel(
                    updated_prompt,
                    prop_descriptions=ref_tags or None,
                    prop_refs=ref_jpegs or None,
                    style_id=active_style,
                )
                with Image.open(io.BytesIO(new_panel_bytes)) as img:
                    spec["panels_b64"][idx] = _encode_panel(img)
                spec["panel_prompts"] = panel_prompts
                spec["regen_count"] = int(spec.get("regen_count", 0)) + 1
            elif decision.layout is None:
                vault_photos = self._fetch_vault_photos(prompt, limit=2)
                ref_jpegs = [p["ref_jpeg"] for p in vault_photos]
                ref_tags = list(dict.fromkeys(t for p in vault_photos for t in p["tags"]))[:6]
                new_panel_bytes = self._generator.generate_single_panel(
                    f"{prompt}. {feedback}",
                    prop_descriptions=ref_tags or None,
                    prop_refs=ref_jpegs or None,
                    style_id=active_style,
                )
                with Image.open(io.BytesIO(new_panel_bytes)) as img:
                    spec["panels_b64"][0] = _encode_panel(img)
                spec["regen_count"] = int(spec.get("regen_count", 0)) + 1
            return self._render(spec, context)

        # Keep-photo redo: keep existing real Robin photo(s), rewrite story & redraw cartoon panels around them!
        if _KEEP_PHOTO_RE.search(feedback) and spec.get("real_photo_slots"):
            import inspect

            kept_slots = [s for s in spec.get("real_photo_slots", []) if 0 <= int(s) < 4]
            old_panels = [_decode_panel(b) for b in spec["panels_b64"]]
            kept_jpegs: list[bytes] = []
            for slot_idx in kept_slots:
                buf = io.BytesIO()
                old_panels[slot_idx].save(buf, format="JPEG", quality=85)
                kept_jpegs.append(buf.getvalue())

            language = str(spec.get("language", "ko"))
            plan_kwargs: dict[str, Any] = {
                "real_photos": kept_jpegs or None,
                "real_slots": kept_slots or None,
            }
            sig = inspect.signature(self._generator.plan_script)
            if "language" in sig.parameters or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
            ):
                plan_kwargs["language"] = language

            script = self._generator.plan_script(f"{prompt} ({feedback})", **plan_kwargs)
            active_style = requested_style or current_style
            grid_bytes = self._generator.generate_grid_2x2(
                script.panel_prompts,
                prop_refs=kept_jpegs[:2] or None,
                style_id=active_style,
                character_continuity=script.character_continuity or None,
            )
            new_panels = split_2x2_grid(grid_bytes)
            for slot_idx in kept_slots:
                new_panels[slot_idx] = old_panels[slot_idx]
            spec["captions"] = list(script.captions)
            spec["bubbles"] = list(script.bubbles)
            spec["panel_prompts"] = list(script.panel_prompts)
            spec["character_continuity"] = script.character_continuity
            spec["panels_b64"] = [_encode_panel(p) for p in new_panels]
            spec["style"] = active_style
            spec["style_label"] = get_style_preset(active_style).label_ko
            spec["regen_count"] = int(spec.get("regen_count", 0)) + 1
            return self._render(spec, context)

        # regen_all or other full visual change
        fresh_ctx = VerticalContext(
            fonts_dir=context.fonts_dir,
            session_id=context.session_id,
            version=context.version,
            options={
                "style": requested_style or current_style,
                "language": spec.get("language", "ko"),
            },
        )
        fresh = self.generate_draft(f"{prompt} ({feedback})", fresh_ctx)
        if decision.layout:
            fresh.spec["layout"] = decision.layout
            return self._render(fresh.spec, fresh_ctx)
        fresh.spec["regen_count"] = int(prev_spec.get("regen_count", 0)) + 1
        return fresh
