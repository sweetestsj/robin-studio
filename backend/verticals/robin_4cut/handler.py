"""Pluggable VerticalHandler for Vertical 1 — 로빈네컷."""
from __future__ import annotations

import base64
import copy
import io
from typing import Any

from PIL import Image

from app.feedback_router import FeedbackDecision
from verticals.base import MediaType, VerticalContext, VerticalId, VerticalOutput

from .clients import FallbackPastelGenerator, FourCutGenerator
from .compositor import LayoutMode, composite_robin_4cut, split_2x2_grid


def _encode_panel(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _decode_panel(b64: str) -> Image.Image:
    with Image.open(io.BytesIO(base64.b64decode(b64))) as img:
        return img.convert("RGB").copy()


class RobinFourCutHandler:
    """Implements Vertical 1 (`로빈네컷`) with $0 text/layout re-compositing and single-panel regen."""

    vertical_id: VerticalId = "robin_4cut"
    media_type: MediaType = "image/png"

    def __init__(
        self,
        generator: FourCutGenerator | None = None,
        vault=None,
    ) -> None:
        self._generator: FourCutGenerator = generator or FallbackPastelGenerator()
        self._vault = vault

    def _fetch_reference_photos(
        self, prompt: str, *, max_refs: int = 2
    ) -> tuple[list[bytes], list[int], list[str]]:
        if self._vault is None:
            return [], [], []
        try:
            matches = self._vault.search(prompt, limit=max_refs)
        except Exception:
            return [], [], []
        refs: list[bytes] = []
        ids: list[int] = []
        tags: list[str] = []
        for cand in matches[:max_refs]:
            try:
                raw = self._vault.load_image_bytes(cand)
                with Image.open(io.BytesIO(raw)) as img:
                    rgb = img.convert("RGB")
                    rgb.thumbnail((768, 768), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    rgb.save(buf, format="JPEG", quality=85)
                    refs.append(buf.getvalue())
                ids.append(cand.asset_id)
                tags.extend(cand.tags[:3])
            except Exception:
                continue
        return refs, ids, list(dict.fromkeys(tags))[:6]

    def _render(self, spec: dict[str, Any], context: VerticalContext) -> VerticalOutput:
        panels = [_decode_panel(b) for b in spec["panels_b64"]]
        layout: LayoutMode = "1x4" if spec.get("layout") == "1x4" else "2x2"
        png_bytes = composite_robin_4cut(
            panels,
            list(spec.get("captions", ["", "", "", ""])),
            layout=layout,
            header_text=str(spec.get("header_text", "로빈네컷")),
            date_label=str(spec.get("date_label", "")),
            fonts_dir=context.fonts_dir,
        )
        return VerticalOutput(spec=spec, media_bytes=png_bytes, media_type="image/png")

    def generate_draft(self, prompt: str, context: VerticalContext) -> VerticalOutput:
        script = self._generator.plan_script(prompt)
        ref_bytes, ref_ids, ref_tags = self._fetch_reference_photos(prompt)
        grid_bytes = self._generator.generate_grid_2x2(
            script.panel_prompts,
            prop_descriptions=ref_tags or None,
            prop_refs=ref_bytes or None,
        )
        panels = split_2x2_grid(grid_bytes)
        spec: dict[str, Any] = {
            "vertical": self.vertical_id,
            "header_text": "로빈네컷",
            "date_label": script.date_label,
            "layout": "2x2",
            "captions": list(script.captions),
            "panel_prompts": list(script.panel_prompts),
            "panels_b64": [_encode_panel(p) for p in panels],
            "ref_asset_ids": ref_ids,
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
        if not prev_spec or "panels_b64" not in prev_spec:
            return self.generate_draft(prompt, context)

        spec = copy.deepcopy(prev_spec)
        spec["last_feedback"] = feedback
        spec["last_feedback_kind"] = decision.kind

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

        if decision.kind == "regen_panel":
            if decision.layout:
                spec["layout"] = decision.layout
            # If user asked for a specific panel (1..4) or redraw, regenerate only that panel
            if decision.panel_index is not None and 1 <= decision.panel_index <= 4:
                idx = decision.panel_index - 1
                panel_prompts = list(spec.get("panel_prompts", [prompt] * 4))
                updated_prompt = f"{panel_prompts[idx]}. Feedback: {feedback}"
                panel_prompts[idx] = updated_prompt
                ref_bytes, _, ref_tags = self._fetch_reference_photos(prompt)
                new_panel_bytes = self._generator.generate_single_panel(
                    updated_prompt,
                    prop_descriptions=ref_tags or None,
                    prop_refs=ref_bytes or None,
                )
                with Image.open(io.BytesIO(new_panel_bytes)) as img:
                    spec["panels_b64"][idx] = _encode_panel(img)
                spec["panel_prompts"] = panel_prompts
                spec["regen_count"] = int(spec.get("regen_count", 0)) + 1
            elif decision.layout is None:
                # Generic redraw without panel index -> regenerate panel 1
                ref_bytes, _, ref_tags = self._fetch_reference_photos(prompt)
                new_panel_bytes = self._generator.generate_single_panel(
                    f"{prompt}. {feedback}",
                    prop_descriptions=ref_tags or None,
                    prop_refs=ref_bytes or None,
                )
                with Image.open(io.BytesIO(new_panel_bytes)) as img:
                    spec["panels_b64"][0] = _encode_panel(img)
                spec["regen_count"] = int(spec.get("regen_count", 0)) + 1
            return self._render(spec, context)

        # regen_all or other full visual change
        fresh = self.generate_draft(f"{prompt} ({feedback})", context)
        if decision.layout:
            fresh.spec["layout"] = decision.layout
            return self._render(fresh.spec, context)
        fresh.spec["regen_count"] = int(prev_spec.get("regen_count", 0)) + 1
        return fresh
