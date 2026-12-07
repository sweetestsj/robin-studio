"""Pluggable VerticalHandler for Vertical 3 — 시네마틱 (10-15s 9:16 MP4 Reel)."""
from __future__ import annotations

import base64
import copy
from datetime import datetime, timezone
from typing import Any

from app.feedback_router import FeedbackDecision
from verticals.base import MediaType, VerticalContext, VerticalId, VerticalOutput
from verticals.vault_query import (
    InMemoryVaultQuery,
    VaultQuery,
    make_fallback_photo_bytes,
)

from .music import get_track_by_id, select_track
from .renderer import REEL_SIZE, SlideInput, render_cinematic_reel

_FALLBACK_ACCENTS = (
    (255, 196, 210),
    (194, 232, 222),
    (255, 218, 172),
    (214, 200, 255),
    (196, 224, 255),
)


class CinematicHandler:
    """Implements Vertical 3 (`시네마틱`) compiling 5–7 Vault photos into a 10–15s MP4 reel."""

    vertical_id: VerticalId = "cinematic"
    media_type: MediaType = "video/mp4"

    def __init__(
        self,
        *,
        vault: VaultQuery | None = None,
        photo_count: int = 5,
        resolution: tuple[int, int] = REEL_SIZE,
        fps: int = 24,
    ) -> None:
        self._vault: VaultQuery = vault or InMemoryVaultQuery()
        self._photo_count = max(5, min(7, photo_count))
        self._resolution = resolution
        self._fps = fps

    def _select_slides(
        self, prompt: str, *, exclude_ids: set[int] | None = None
    ) -> tuple[list[dict[str, Any]], list[int]]:
        from verticals.vault_query import rerank_candidates_hybrid

        pool = self._vault.search(
            prompt, limit=max(self._photo_count * 6, 30), exclude_ids=exclude_ids
        )
        matches = rerank_candidates_hybrid(
            pool,
            prompt,
            top_k=self._photo_count,
            min_hours_apart=2.0,
            jitter=0.08 if exclude_ids is None else 0.0,
            exclude_unrelated_events=True,
        )
        if len(matches) < self._photo_count and exclude_ids:
            extra_pool = self._vault.search(
                prompt,
                limit=max((self._photo_count - len(matches)) * 6, 18),
                exclude_ids={m.asset_id for m in matches},
            )
            matches.extend(
                rerank_candidates_hybrid(
                    extra_pool,
                    prompt,
                    top_k=self._photo_count - len(matches),
                    min_hours_apart=2.0,
                    jitter=0.0,
                    exclude_unrelated_events=True,
                )
            )

        serialized: list[dict[str, Any]] = []
        asset_ids: list[int] = []
        for cand in matches[: self._photo_count]:
            raw = self._vault.load_image_bytes(cand)
            serialized.append(
                {
                    "asset_id": cand.asset_id,
                    "face_bbox": cand.face_bbox,
                    "image_b64": base64.b64encode(raw).decode("ascii"),
                }
            )
            asset_ids.append(cand.asset_id)

        # Pad to minimum 5 slides with distinct soft pastel scenes when Vault has fewer photos
        while len(serialized) < self._photo_count:
            accent = _FALLBACK_ACCENTS[len(serialized) % len(_FALLBACK_ACCENTS)]
            raw = make_fallback_photo_bytes(size=(720, 1280), accent=accent)
            serialized.append(
                {
                    "asset_id": None,
                    "face_bbox": None,
                    "image_b64": base64.b64encode(raw).decode("ascii"),
                }
            )
        return serialized, asset_ids

    def _render(self, spec: dict[str, Any], context: VerticalContext) -> VerticalOutput:
        track = get_track_by_id(str(spec.get("track_id", "warm_lullaby")))
        slides = [
            SlideInput(
                image_bytes=base64.b64decode(s["image_b64"]),
                face_bbox=s.get("face_bbox"),
            )
            for s in spec["slides"]
        ]
        mp4_bytes = render_cinematic_reel(
            slides,
            title=str(spec.get("title", "로빈이의 하루")),
            subtitle=str(spec.get("subtitle", "")),
            date_label=str(spec.get("date_label", "")),
            track=track,
            fonts_dir=context.fonts_dir,
            resolution=self._resolution,
            fps=self._fps,
        )
        return VerticalOutput(spec=spec, media_bytes=mp4_bytes, media_type="video/mp4")

    def generate_draft(self, prompt: str, context: VerticalContext) -> VerticalOutput:
        slides_data, asset_ids = self._select_slides(prompt)
        track = select_track(prompt)
        clean_title = prompt.strip()[:26] or "로빈이의 반짝이는 순간"
        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")

        spec: dict[str, Any] = {
            "vertical": self.vertical_id,
            "title": clean_title,
            "subtitle": f"{track.title_ko} · {len(slides_data)}장의 추억",
            "date_label": today,
            "track_id": track.id,
            "track_title": track.title_ko,
            "track_mood": track.mood,
            "track_bpm": track.bpm,
            "xfade_transition": track.xfade_transition,
            "seen_track_ids": [track.id],
            "asset_ids": asset_ids,
            "seen_asset_ids": list(asset_ids),
            "slides": slides_data,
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
        if not prev_spec or "slides" not in prev_spec:
            return self.generate_draft(prompt, context)

        spec = copy.deepcopy(prev_spec)
        spec["last_feedback"] = feedback
        spec["last_feedback_kind"] = decision.kind

        if decision.kind == "text_edit":
            new_text = decision.quoted_text or feedback.strip()
            if "날짜" in feedback:
                spec["date_label"] = new_text
            elif "부제" in feedback or "서브" in feedback:
                spec["subtitle"] = new_text
            else:
                spec["title"] = new_text
            return self._render(spec, context)

        if decision.kind == "swap_music":
            seen_tracks = set(spec.get("seen_track_ids", []))
            next_track = select_track(feedback, exclude_ids=seen_tracks)
            if next_track.id in seen_tracks:
                seen_tracks = {next_track.id}
            else:
                seen_tracks.add(next_track.id)
            spec["track_id"] = next_track.id
            spec["track_title"] = next_track.title_ko
            spec["track_mood"] = next_track.mood
            spec["track_bpm"] = next_track.bpm
            spec["xfade_transition"] = next_track.xfade_transition
            spec["seen_track_ids"] = sorted(seen_tracks)
            spec["subtitle"] = f"{next_track.title_ko} · {len(spec['slides'])}장의 추억"
            return self._render(spec, context)

        if decision.kind == "swap_photo":
            seen_assets = set(int(i) for i in spec.get("seen_asset_ids", []) if i is not None)
            slides_data, asset_ids = self._select_slides(prompt, exclude_ids=seen_assets)
            spec["slides"] = slides_data
            spec["asset_ids"] = asset_ids
            spec["seen_asset_ids"] = sorted(seen_assets.union(asset_ids))
            return self._render(spec, context)

        # regen_all
        return self.generate_draft(f"{prompt} ({feedback})", context)
