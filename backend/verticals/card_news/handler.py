"""Pluggable VerticalHandler for Vertical 2 — 카드뉴스 (1080x1350 single PNG)."""
from __future__ import annotations

import base64
import copy
from typing import Any

from app.feedback_router import FeedbackDecision
from verticals.base import MediaType, VerticalContext, VerticalId, VerticalOutput
from verticals.vault_query import (
    InMemoryVaultQuery,
    VaultCandidate,
    VaultQuery,
    make_fallback_photo_bytes,
)

from .clients import (
    CardCopyWriter,
    FallbackCardCopyWriter,
    PhotoStylizer,
    SoftPastelStylizer,
)
from .compositor import composite_card_news


class CardNewsHandler:
    """Implements Vertical 2 (`카드뉴스`) with semantic Vault selection, raw/stylized toggle, and $0 text edits."""

    vertical_id: VerticalId = "card_news"
    media_type: MediaType = "image/png"

    def __init__(
        self,
        *,
        vault: VaultQuery | None = None,
        copywriter: CardCopyWriter | None = None,
        stylizer: PhotoStylizer | None = None,
    ) -> None:
        self._vault: VaultQuery = vault or InMemoryVaultQuery()
        self._copywriter: CardCopyWriter = copywriter or FallbackCardCopyWriter()
        self._stylizer: PhotoStylizer = stylizer or SoftPastelStylizer()

    def _select_candidate(
        self, prompt: str, *, exclude_ids: set[int] | None = None
    ) -> tuple[VaultCandidate | None, bytes]:
        matches = self._vault.search(prompt, limit=1, exclude_ids=exclude_ids)
        if not matches and exclude_ids:
            # Wrap around to the full Vault if every asset was already cycled
            matches = self._vault.search(prompt, limit=1)
        if not matches:
            return None, make_fallback_photo_bytes()
        cand = matches[0]
        return cand, self._vault.load_image_bytes(cand)

    def _render(self, spec: dict[str, Any], context: VerticalContext) -> VerticalOutput:
        if spec.get("stylized"):
            if not spec.get("stylized_photo_b64"):
                raw_bytes = base64.b64decode(spec["raw_photo_b64"])
                styled_bytes = self._stylizer.stylize(raw_bytes)
                spec["stylized_photo_b64"] = base64.b64encode(styled_bytes).decode("ascii")
            photo_bytes = base64.b64decode(spec["stylized_photo_b64"])
        else:
            photo_bytes = base64.b64decode(spec["raw_photo_b64"])

        png_bytes = composite_card_news(
            photo_bytes,
            headline=str(spec.get("headline", "")),
            subtext=str(spec.get("subtext", "")),
            badge=str(spec.get("badge", "로빈의 하루")),
            date_label=str(spec.get("date_label", "")),
            stylized=bool(spec.get("stylized", False)),
            face_bbox=spec.get("face_bbox"),
            fonts_dir=context.fonts_dir,
        )
        return VerticalOutput(spec=spec, media_bytes=png_bytes, media_type="image/png")

    def generate_draft(self, prompt: str, context: VerticalContext) -> VerticalOutput:
        cand, raw_bytes = self._select_candidate(prompt)
        copy_obj = self._copywriter.write_copy(prompt, tags=cand.tags if cand else None)
        spec: dict[str, Any] = {
            "vertical": self.vertical_id,
            "badge": copy_obj.badge,
            "headline": copy_obj.headline,
            "subtext": copy_obj.subtext,
            "date_label": copy_obj.date_label,
            "stylized": False,
            "asset_id": cand.asset_id if cand else None,
            "source_type": cand.source_type if cand else "fallback",
            "seen_asset_ids": [cand.asset_id] if cand else [],
            "face_bbox": cand.face_bbox if cand else None,
            "raw_photo_b64": base64.b64encode(raw_bytes).decode("ascii"),
            "stylized_photo_b64": None,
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
        if not prev_spec or "raw_photo_b64" not in prev_spec:
            return self.generate_draft(prompt, context)

        spec = copy.deepcopy(prev_spec)
        spec["last_feedback"] = feedback
        spec["last_feedback_kind"] = decision.kind

        if decision.kind == "text_edit":
            # Instant $0 deterministic re-composite
            new_text = decision.quoted_text or feedback.strip()
            if "날짜" in feedback:
                spec["date_label"] = new_text
            elif "배지" in feedback or "태그" in feedback:
                spec["badge"] = new_text
            elif "부제" in feedback or "서브" in feedback:
                spec["subtext"] = new_text
            else:
                spec["headline"] = new_text
            return self._render(spec, context)

        if decision.kind == "toggle_stylize":
            lowered = feedback.lower()
            if "원본" in lowered or "실사" in lowered:
                spec["stylized"] = False
            elif "일러스트" in lowered or "만화" in lowered:
                spec["stylized"] = True
            else:
                spec["stylized"] = not bool(spec.get("stylized", False))
            return self._render(spec, context)

        if decision.kind == "swap_photo":
            seen = set(int(i) for i in spec.get("seen_asset_ids", []) if i is not None)
            cand, raw_bytes = self._select_candidate(prompt, exclude_ids=seen)
            if cand is not None:
                if cand.asset_id in seen:
                    seen = {cand.asset_id}
                else:
                    seen.add(cand.asset_id)
                spec["asset_id"] = cand.asset_id
                spec["source_type"] = cand.source_type
                spec["face_bbox"] = cand.face_bbox
                spec["seen_asset_ids"] = sorted(seen)
            spec["raw_photo_b64"] = base64.b64encode(raw_bytes).decode("ascii")
            spec["stylized_photo_b64"] = None
            return self._render(spec, context)

        # regen_all: re-plan copy + pick next photo
        seen = set(int(i) for i in spec.get("seen_asset_ids", []) if i is not None)
        cand, raw_bytes = self._select_candidate(f"{prompt} {feedback}", exclude_ids=seen)
        copy_obj = self._copywriter.write_copy(f"{prompt} ({feedback})", tags=cand.tags if cand else None)
        spec["badge"] = copy_obj.badge
        spec["headline"] = copy_obj.headline
        spec["subtext"] = copy_obj.subtext
        spec["date_label"] = copy_obj.date_label
        if cand is not None:
            seen.add(cand.asset_id)
            spec["asset_id"] = cand.asset_id
            spec["source_type"] = cand.source_type
            spec["face_bbox"] = cand.face_bbox
            spec["seen_asset_ids"] = sorted(seen)
        spec["raw_photo_b64"] = base64.b64encode(raw_bytes).decode("ascii")
        spec["stylized_photo_b64"] = None
        return self._render(spec, context)
