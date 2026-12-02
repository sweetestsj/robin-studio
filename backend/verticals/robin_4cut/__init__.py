"""Vertical 1 — 로빈네컷 (Soft pastel 4-cut cartoon with deterministic Hangul compositor)."""
from .character_sheet import ROBIN_CHARACTER_SHEET, build_2x2_grid_prompt, build_single_panel_prompt
from .clients import FallbackPastelGenerator, FourCutGenerator, FourCutScript, GeminiFourCutGenerator
from .compositor import LayoutMode, composite_robin_4cut, split_2x2_grid
from .handler import RobinFourCutHandler

__all__ = [
    "ROBIN_CHARACTER_SHEET",
    "build_2x2_grid_prompt",
    "build_single_panel_prompt",
    "FallbackPastelGenerator",
    "FourCutGenerator",
    "FourCutScript",
    "GeminiFourCutGenerator",
    "LayoutMode",
    "composite_robin_4cut",
    "split_2x2_grid",
    "RobinFourCutHandler",
]
