"""Pluggable vertical protocol and M2 deterministic placeholder handlers."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from app.feedback_router import FeedbackDecision

VerticalId = Literal["robin_4cut", "photo_4cut", "card_news", "cinematic"]
MediaType = Literal["image/png", "video/mp4"]

DEFAULT_MEDIA_TYPES: dict[VerticalId, MediaType] = {
    "robin_4cut": "image/png",
    "photo_4cut": "image/png",
    "card_news": "image/png",
    "cinematic": "video/mp4",
}


class NoMatchingPhotoError(ValueError):
    """Raised when the Vault has no photo that fits the user's requested story without an awkward mismatch."""


@dataclass(frozen=True)
class VerticalContext:
    """Shared runtime context passed to vertical handlers."""

    fonts_dir: str = "assets/fonts"
    session_id: str = ""
    version: int = 1
    options: dict[str, Any] = field(default_factory=dict)


@dataclass
class VerticalOutput:
    """Artifact produced by a vertical for a single session version."""

    spec: dict[str, Any] = field(default_factory=dict)
    media_bytes: bytes | None = None
    media_type: MediaType = "image/png"


class VerticalHandler(Protocol):
    vertical_id: VerticalId
    media_type: MediaType

    def generate_draft(self, prompt: str, context: VerticalContext) -> VerticalOutput: ...

    def apply_feedback(
        self,
        prompt: str,
        prev_spec: dict[str, Any],
        feedback: str,
        decision: FeedbackDecision,
        context: VerticalContext,
    ) -> VerticalOutput: ...


class StubVerticalHandler:
    """Deterministic vertical handler used in M2 until M3/M4/M5 pipelines are plugged in."""

    def __init__(self, vertical_id: VerticalId) -> None:
        self.vertical_id: VerticalId = vertical_id
        self.media_type: MediaType = DEFAULT_MEDIA_TYPES[vertical_id]

    def generate_draft(self, prompt: str, context: VerticalContext) -> VerticalOutput:
        spec: dict[str, Any] = {
            "vertical": self.vertical_id,
            "title": prompt[:40],
            "prompt": prompt,
            "layout": "2x2" if self.vertical_id == "robin_4cut" else None,
            "stylized": False,
            "photo_variant": 0,
            "music_variant": 0,
            "regen_count": 0,
        }
        return VerticalOutput(spec=spec, media_bytes=None, media_type=self.media_type)

    def apply_feedback(
        self,
        prompt: str,
        prev_spec: dict[str, Any],
        feedback: str,
        decision: FeedbackDecision,
        context: VerticalContext,
    ) -> VerticalOutput:
        spec = copy.deepcopy(prev_spec) if prev_spec else {"vertical": self.vertical_id}
        spec["last_feedback"] = feedback
        spec["last_feedback_kind"] = decision.kind

        if decision.kind == "text_edit":
            if decision.quoted_text:
                spec["title"] = decision.quoted_text
            else:
                spec["caption_override"] = feedback
        elif decision.kind == "swap_photo":
            spec["photo_variant"] = int(spec.get("photo_variant", 0)) + 1
        elif decision.kind == "swap_music":
            spec["music_variant"] = int(spec.get("music_variant", 0)) + 1
        elif decision.kind == "toggle_stylize":
            spec["stylized"] = not bool(spec.get("stylized", False))
        elif decision.kind == "regen_panel":
            if decision.layout:
                spec["layout"] = decision.layout
            if decision.panel_index is not None:
                spec["last_regen_panel"] = decision.panel_index
            spec["regen_count"] = int(spec.get("regen_count", 0)) + 1
        elif decision.kind == "regen_all":
            if decision.layout:
                spec["layout"] = decision.layout
            spec["regen_count"] = int(spec.get("regen_count", 0)) + 1

        return VerticalOutput(spec=spec, media_bytes=None, media_type=self.media_type)


class VerticalRegistry:
    """Registry mapping each `VerticalId` to its active `VerticalHandler`."""

    def __init__(self, handlers: dict[VerticalId, VerticalHandler] | None = None) -> None:
        self._handlers: dict[VerticalId, VerticalHandler] = dict(handlers or {})

    def register(self, handler: VerticalHandler) -> None:
        self._handlers[handler.vertical_id] = handler

    def get(self, vertical_id: VerticalId) -> VerticalHandler:
        if vertical_id not in self._handlers:
            raise KeyError(f"Unknown vertical: {vertical_id}")
        return self._handlers[vertical_id]


def build_default_registry(
    *,
    gemini_api_key: str = "",
    gemini_text_model: str = "gemini-flash-latest",
    gemini_image_model: str = "gemini-3.1-flash-image",
    vault_query=None,
) -> VerticalRegistry:
    from verticals.card_news import (
        CardNewsHandler,
        FallbackCardCopyWriter,
        GeminiCardCopyWriter,
    )
    from verticals.cinematic import CinematicHandler
    from verticals.photo_4cut import (
        FallbackPhotoCurator,
        GeminiPhotoCurator,
        PhotoFourCutHandler,
    )
    from verticals.robin_4cut import (
        FallbackPastelGenerator,
        GeminiFourCutGenerator,
        RobinFourCutHandler,
    )

    registry = VerticalRegistry()
    fourcut_gen = (
        GeminiFourCutGenerator(
            api_key=gemini_api_key,
            text_model=gemini_text_model,
            image_model=gemini_image_model,
        )
        if gemini_api_key
        else FallbackPastelGenerator()
    )
    registry.register(RobinFourCutHandler(generator=fourcut_gen, vault=vault_query))

    photo_curator = (
        GeminiPhotoCurator(api_key=gemini_api_key, model=gemini_text_model)
        if gemini_api_key
        else FallbackPhotoCurator()
    )
    registry.register(PhotoFourCutHandler(vault=vault_query, curator=photo_curator))

    copywriter = (
        GeminiCardCopyWriter(api_key=gemini_api_key, model=gemini_text_model)
        if gemini_api_key
        else FallbackCardCopyWriter()
    )
    registry.register(CardNewsHandler(vault=vault_query, copywriter=copywriter))
    registry.register(CinematicHandler(vault=vault_query))
    return registry
