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

    def _select_shortlist(
        self, prompt: str, *, limit: int = 5, exclude_ids: set[int] | None = None
    ) -> list[tuple[VaultCandidate, bytes, bytes]]:
        import io
        from PIL import Image, ImageOps
        from verticals.vault_query import rerank_candidates_hybrid

        pool = self._vault.search(prompt, limit=max(limit * 5, 24), exclude_ids=exclude_ids)
        if not pool and exclude_ids:
            # Wrap around to the full Vault if every asset was already cycled
            pool = self._vault.search(prompt, limit=max(limit * 5, 24))
        ranked = rerank_candidates_hybrid(
            pool,
            prompt,
            top_k=limit,
            min_hours_apart=2.0,
            jitter=0.08 if exclude_ids is None else 0.0,
            exclude_unrelated_events=True,
        )
        shortlist: list[tuple[VaultCandidate, bytes, bytes]] = []
        for cand in ranked[:limit]:
            try:
                raw = self._vault.load_image_bytes(cand)
                with Image.open(io.BytesIO(raw)) as img:
                    rgb = ImageOps.exif_transpose(img).convert("RGB")
                    rgb.thumbnail((512, 512), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    rgb.save(buf, format="JPEG", quality=82)
                    thumb = buf.getvalue()
                shortlist.append((cand, raw, thumb))
            except Exception:
                continue
        return shortlist

    def _select_candidate(
        self, prompt: str, *, exclude_ids: set[int] | None = None
    ) -> tuple[VaultCandidate | None, bytes]:
        shortlist = self._select_shortlist(prompt, limit=1, exclude_ids=exclude_ids)
        if not shortlist:
            return None, make_fallback_photo_bytes()
        cand, raw, _ = shortlist[0]
        return cand, raw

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
        import inspect
        from verticals.base import NoMatchingPhotoError

        language = str(context.options.get("language", "ko")) if context.options else "ko"
        if language not in ("ko", "en"):
            language = "ko"

        shortlist = self._select_shortlist(prompt, limit=5)
        cand: VaultCandidate | None = shortlist[0][0] if shortlist else None
        raw_bytes: bytes = shortlist[0][1] if shortlist else make_fallback_photo_bytes()

        writer_kwargs: dict[str, Any] = {"tags": cand.tags if cand else None}
        sig = inspect.signature(self._copywriter.write_copy)
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        if shortlist and ("candidate_photos" in sig.parameters or has_var_kw):
            writer_kwargs["candidate_photos"] = [thumb for _, _, thumb in shortlist]
            writer_kwargs["candidate_metadata"] = [
                {
                    "tags": c.tags[:5],
                    "mood": c.mood,
                    "taken_at": c.taken_at.strftime("%Y-%m-%d") if c.taken_at else None,
                }
                for c, _, _ in shortlist
            ]
        if "language" in sig.parameters or has_var_kw:
            writer_kwargs["language"] = language

        copy_obj = self._copywriter.write_copy(prompt, **writer_kwargs)

        if copy_obj.selected_photo_index is not None:
            if copy_obj.selected_photo_index < 0 or copy_obj.selected_photo_index >= len(shortlist):
                msg = (
                    "No matching Robin photo was found for this topic. Please try a different theme!"
                    if language == "en"
                    else "적절한 로빈이 사진이 없네요. 다른 주제를 시도해 보세요!"
                )
                raise NoMatchingPhotoError(msg)
            cand, raw_bytes, _ = shortlist[copy_obj.selected_photo_index]

        spec: dict[str, Any] = {
            "vertical": self.vertical_id,
            "language": language,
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
