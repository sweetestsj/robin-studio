"""Locked Robin Character Sheet and text-free 2x2 prompt builders."""
from __future__ import annotations

ROBIN_CHARACTER_SHEET = (
    "Character Sheet — Robin (로빈): adorable 2-year-old Korean toddler with soft round cheeks, "
    "fluffy warm-brown bob hair with tiny bangs, big sparkling dark-brown eyes, cheerful rosy blush, "
    "wearing a cozy pastel butter-yellow knit sweater over light denim overalls and soft white socks. "
    "Art style: warm Korean children's storybook watercolor & soft pastel gouache illustration, "
    "gentle rounded line art, creamy pastel palette (#FFF8F0, #FFD6E0, #FFE8B6, #C9E4DE), "
    "cozy soft lighting, consistent character face and proportions across all 4 panels."
)

NO_TEXT_GUARDRAIL = (
    "STRICT RULE: ABSOLUTELY NO TEXT, NO LETTERS, NO KOREAN HANGUL, NO ENGLISH WORDS, "
    "NO NUMBERS, NO SPEECH BUBBLES, NO SIGNAGE, NO WATERMARKS anywhere inside the illustration. "
    "Pure visual storytelling only."
)


REFERENCE_PHOTO_INSTRUCTION = (
    "IMPORTANT CHARACTER REFERENCE: Use the attached real reference photo(s) of the child (로빈 / Robin) "
    "to faithfully match their actual face, eyes, hairstyle, age, and likeness across all panels, "
    "translated into a soft Korean pastel storybook watercolor & gouache 4-cut cartoon style."
)


def build_2x2_grid_prompt(
    panel_prompts: list[str],
    *,
    prop_descriptions: list[str] | None = None,
    has_reference_photos: bool = False,
) -> str:
    """Build a text-free 2x2 pastel illustration prompt locked to the Robin Character Sheet."""
    if len(panel_prompts) != 4:
        raise ValueError("Expected exactly 4 panel prompts")
    ref_line = f"{REFERENCE_PHOTO_INSTRUCTION}\n\n" if has_reference_photos else ""
    props_line = ""
    if prop_descriptions:
        props_line = f"\nVault Prop References to weave naturally into the scenes: {', '.join(prop_descriptions)}."

    return (
        f"{ref_line}{ROBIN_CHARACTER_SHEET}{props_line}\n\n"
        "Create a clean 2x2 four-panel square grid illustration (4 equal quadrants, thin white gutter, "
        "no outer border, no panel numbers):\n"
        f"- Top-left panel (1): {panel_prompts[0]}\n"
        f"- Top-right panel (2): {panel_prompts[1]}\n"
        f"- Bottom-left panel (3): {panel_prompts[2]}\n"
        f"- Bottom-right panel (4): {panel_prompts[3]}\n\n"
        f"{NO_TEXT_GUARDRAIL}"
    )


def build_single_panel_prompt(
    panel_prompt: str,
    *,
    prop_descriptions: list[str] | None = None,
    has_reference_photos: bool = False,
) -> str:
    """Build a text-free single square panel prompt for targeted panel regeneration."""
    ref_line = f"{REFERENCE_PHOTO_INSTRUCTION}\n\n" if has_reference_photos else ""
    props_line = ""
    if prop_descriptions:
        props_line = f"\nVault Prop References: {', '.join(prop_descriptions)}."
    return (
        f"{ref_line}{ROBIN_CHARACTER_SHEET}{props_line}\n\n"
        f"Single square illustration panel: {panel_prompt}\n\n"
        f"{NO_TEXT_GUARDRAIL}"
    )
