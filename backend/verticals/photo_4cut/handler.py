"""Pluggable VerticalHandler for 로빈네컷 (pure real-photo 인생네컷 2x2/1x4 photo-booth curation)."""
from __future__ import annotations

import base64
import copy
import io
from typing import Any

from PIL import Image, ImageOps

from app.feedback_router import FeedbackDecision
from verticals.base import (
    MediaType,
    NoMatchingPhotoError,
    VerticalContext,
    VerticalId,
    VerticalOutput,
)
from verticals.robin_4cut.handler import _face_aware_panel
from verticals.vault_query import InMemoryVaultQuery, VaultQuery, rerank_candidates_hybrid

from .compositor import LayoutMode, composite_photo_4cut
from .curator import FallbackPhotoCurator, PhotoCurator
from .frames import DEFAULT_FRAME_ID, detect_frame_from_text, get_frame_preset


def _encode_panel(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _decode_panel(b64: str) -> Image.Image:
    with Image.open(io.BytesIO(base64.b64decode(b64))) as img:
        return img.convert("RGB").copy()


class PhotoFourCutHandler:
    """Implements `로빈네컷` (`photo_4cut`): curates 2–4 best matching real Robin photos into a Korean 인생네컷 frame."""

    vertical_id: VerticalId = "photo_4cut"
    media_type: MediaType = "image/png"

    def __init__(
        self,
        *,
        vault: VaultQuery | None = None,
        curator: PhotoCurator | None = None,
    ) -> None:
        self._vault: VaultQuery = vault or InMemoryVaultQuery()
        self._curator: PhotoCurator = curator or FallbackPhotoCurator()

    def _fetch_shortlist(
        self,
        prompt: str,
        *,
        limit: int = 8,
        exclude_ids: set[int] | None = None,
    ) -> list[dict[str, Any]]:
        pool = self._vault.search(prompt, limit=max(limit * 4, 32), exclude_ids=exclude_ids)
        if not pool and exclude_ids:
            pool = self._vault.search(prompt, limit=max(limit * 4, 32))
        ranked = rerank_candidates_hybrid(
            pool,
            prompt,
            top_k=limit,
            min_hours_apart=0.25,  # Allow same-day event variety while still skipping identical burst shots
            jitter=0.08 if exclude_ids is None else 0.0,
            exclude_unrelated_events=True,
        )
        items: list[dict[str, Any]] = []
        for cand in ranked[:limit]:
            try:
                raw = self._vault.load_image_bytes(cand)
                with Image.open(io.BytesIO(raw)) as img:
                    rgb = ImageOps.exif_transpose(img).convert("RGB")
                    rgb.thumbnail((512, 512), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    rgb.save(buf, format="JPEG", quality=82)
                    thumb = buf.getvalue()
                items.append(
                    {
                        "asset_id": cand.asset_id,
                        "raw_bytes": raw,
                        "thumb_jpeg": thumb,
                        "face_bbox": cand.face_bbox,
                        "tags": list(cand.tags[:5]),
                        "mood": cand.mood,
                        "caption": cand.caption,
                        "taken_at": cand.taken_at.strftime("%Y-%m-%d") if cand.taken_at else None,
                    }
                )
            except Exception:
                continue
        return items

    @staticmethod
    def _build_warning(filled_count: int, language: str) -> str | None:
        if filled_count >= 4:
            return None
        if language == "en":
            return f"Only {filled_count} matching photos were found — tap a slot button below to fill or swap any photo!"
        return f"적절한 사진이 {filled_count}장만 있어 빈 칸을 남겨두었어요. 아래 번호 버튼으로 다른 사진을 채워볼 수 있어요!"

    def _render(self, spec: dict[str, Any], context: VerticalContext) -> VerticalOutput:
        panels: list[Image.Image | None] = [
            _decode_panel(b) if b else None for b in spec["panels_b64"]
        ]
        layout: LayoutMode = "1x4" if spec.get("layout") == "1x4" else "2x2"
        language = str(spec.get("language", "ko"))
        missing_label = "Not enough matching photos" if language == "en" else "적절한 사진이 부족해요"
        png_bytes = composite_photo_4cut(
            panels,
            frame_id=str(spec.get("frame", DEFAULT_FRAME_ID)),
            layout=layout,
            title_text=str(spec.get("title", "ROBIN 4-CUT" if language == "en" else "로빈네컷")),
            date_label=str(spec.get("date_label", "")),
            missing_label=missing_label,
            fonts_dir=context.fonts_dir,
        )
        return VerticalOutput(spec=spec, media_bytes=png_bytes, media_type="image/png")

    def generate_draft(self, prompt: str, context: VerticalContext) -> VerticalOutput:
        language = str(context.options.get("language", "ko")) if context.options else "ko"
        if language not in ("ko", "en"):
            language = "ko"

        raw_frame = context.options.get("frame") if context.options else None
        detected_frame = detect_frame_from_text(prompt)
        preset = get_frame_preset(str(raw_frame) if raw_frame else (detected_frame or DEFAULT_FRAME_ID))

        shortlist = self._fetch_shortlist(prompt, limit=8)
        if len(shortlist) < 2:
            msg = (
                "Not enough matching Robin photos were found for this theme. Please try a different theme!"
                if language == "en"
                else "이 주제에 적절한 로빈이 사진이 부족해요. 다른 주제를 시도해 보세요!"
            )
            raise NoMatchingPhotoError(msg)

        curation = self._curator.curate(
            prompt,
            candidate_photos=[item["thumb_jpeg"] for item in shortlist],
            candidate_metadata=[
                {
                    "caption": item.get("caption"),
                    "tags": item["tags"],
                    "mood": item.get("mood"),
                    "taken_at": item.get("taken_at"),
                }
                for item in shortlist
            ],
            max_photos=4,
            language=language,
        )

        chosen = [shortlist[i] for i in curation.selected_indices if 0 <= i < len(shortlist)][:4]
        if len(chosen) < 2:
            msg = (
                "Not enough matching Robin photos were found for this theme. Please try a different theme!"
                if language == "en"
                else "이 주제에 적절한 로빈이 사진이 부족해요. 다른 주제를 시도해 보세요!"
            )
            raise NoMatchingPhotoError(msg)

        panels_b64: list[str | None] = [None, None, None, None]
        asset_ids: list[int | None] = [None, None, None, None]
        for idx, item in enumerate(chosen):
            cropped = _face_aware_panel(
                item["raw_bytes"],
                face_bbox=item["face_bbox"],
                size=(540, 600),
            )
            panels_b64[idx] = _encode_panel(cropped)
            asset_ids[idx] = int(item["asset_id"])

        filled_count = sum(1 for a in asset_ids if a is not None)
        seen_ids = [int(a) for a in asset_ids if a is not None]
        spec: dict[str, Any] = {
            "vertical": self.vertical_id,
            "language": language,
            "title": curation.title,
            "date_label": curation.date_label,
            "layout": "2x2",
            "frame": preset.id,
            "frame_label": preset.label_en if language == "en" else preset.label_ko,
            "matched_count": filled_count,
            "warning": self._build_warning(filled_count, language),
            "asset_ids": asset_ids,
            "seen_asset_ids": seen_ids,
            "panels_b64": panels_b64,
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
        if not prev_spec or "panels_b64" not in prev_spec:
            return self.generate_draft(prompt, context)

        spec = copy.deepcopy(prev_spec)
        spec["last_feedback"] = feedback
        spec["last_feedback_kind"] = decision.kind
        language = str(spec.get("language", "ko"))

        # 1. $0 Frame switch (via detected frame keyword or toggle_stylize)
        requested_frame = detect_frame_from_text(feedback)
        if requested_frame is not None or decision.kind == "toggle_stylize":
            preset = get_frame_preset(requested_frame or str(spec.get("frame", DEFAULT_FRAME_ID)))
            spec["frame"] = preset.id
            spec["frame_label"] = preset.label_en if language == "en" else preset.label_ko
            if decision.layout:
                spec["layout"] = decision.layout
            return self._render(spec, context)

        # 2. $0 Title / Date / Layout edit
        if decision.kind == "text_edit":
            new_text = decision.quoted_text or feedback.strip()
            if "날짜" in feedback or "date" in feedback.lower():
                spec["date_label"] = new_text
            elif decision.layout and not decision.quoted_text:
                spec["layout"] = decision.layout
            else:
                spec["title"] = new_text
            if decision.layout:
                spec["layout"] = decision.layout
            return self._render(spec, context)

        # 3. $0 Per-slot or full 4-photo swap!
        if decision.kind == "swap_photo" or decision.panel_index is not None:
            seen = set(int(i) for i in spec.get("seen_asset_ids", []) if i is not None)
            panels_b64: list[str | None] = list(spec["panels_b64"])
            asset_ids: list[int | None] = list(spec.get("asset_ids", [None, None, None, None]))

            if decision.panel_index is not None and 1 <= decision.panel_index <= 4:
                target_slots = [decision.panel_index - 1]
            else:
                target_slots = [0, 1, 2, 3]

            fresh = self._fetch_shortlist(prompt, limit=len(target_slots), exclude_ids=seen)
            for slot_idx, item in zip(target_slots, fresh):
                cropped = _face_aware_panel(
                    item["raw_bytes"],
                    face_bbox=item["face_bbox"],
                    size=(540, 600),
                )
                panels_b64[slot_idx] = _encode_panel(cropped)
                aid = int(item["asset_id"])
                asset_ids[slot_idx] = aid
                seen.add(aid)

            filled_count = sum(1 for a in asset_ids if a is not None)
            spec["panels_b64"] = panels_b64
            spec["asset_ids"] = asset_ids
            spec["seen_asset_ids"] = sorted(seen)
            spec["matched_count"] = filled_count
            spec["warning"] = self._build_warning(filled_count, language)
            if decision.layout:
                spec["layout"] = decision.layout
            return self._render(spec, context)

        # 4. Layout-only switch
        if decision.layout:
            spec["layout"] = decision.layout
            return self._render(spec, context)

        # 5. Full fresh curation
        fresh_ctx = VerticalContext(
            fonts_dir=context.fonts_dir,
            session_id=context.session_id,
            version=context.version,
            options={"frame": spec.get("frame", DEFAULT_FRAME_ID), "language": language},
        )
        return self.generate_draft(f"{prompt} ({feedback})", fresh_ctx)
