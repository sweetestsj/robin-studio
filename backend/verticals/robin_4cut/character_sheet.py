"""Locked Robin Character Sheet, drawing style presets, and text-free 2x2 prompt builders."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StylePreset:
    """Visual art style preset for 로빈네컷."""

    id: str
    label_ko: str
    prompt_directive: str
    keywords: tuple[str, ...]


STYLE_PRESETS: dict[str, StylePreset] = {
    "pastel": StylePreset(
        id="pastel",
        label_ko="파스텔 동화",
        prompt_directive=(
            "Art style: warm Korean children's storybook watercolor & soft pastel gouache illustration, "
            "gentle rounded line art, creamy pastel palette (#FFF8F0, #FFD6E0, #FFE8B6, #C9E4DE), cozy soft lighting."
        ),
        keywords=("파스텔", "동화", "pastel"),
    ),
    "instatoon": StylePreset(
        id="instatoon",
        label_ko="인스타툰",
        prompt_directive=(
            "Art style: trendy Korean Instagram 4-cut diary webtoon (인스타툰), clean warm dark-brown outlines, "
            "charming flat cozy pastel colors, expressive cute chibi-toddler emotions, simple neat backgrounds."
        ),
        keywords=("인스타툰", "인스타", "웹툰", "instatoon"),
    ),
    "ghibli": StylePreset(
        id="ghibli",
        label_ko="지브리 감성",
        prompt_directive=(
            "Art style: nostalgic Japanese hand-painted animated film illustration, lush sunlit gouache backgrounds, "
            "warm golden-hour lighting, soft painterly sky and foliage, expressive gentle hand-drawn character art."
        ),
        keywords=("지브리", "애니", "ghibli"),
    ),
    "crayon": StylePreset(
        id="crayon",
        label_ko="크레파스 일기",
        prompt_directive=(
            "Art style: warm Korean childhood picture diary (그림일기) drawn with oil pastels, wax crayons, and "
            "colored pencils on textured cream sketchbook paper, playful hand-drawn charm and cozy warmth."
        ),
        keywords=("크레파스", "그림일기", "색연필", "crayon"),
    ),
    "clay3d": StylePreset(
        id="clay3d",
        label_ko="클레이 3D",
        prompt_directive=(
            "Art style: adorable tactile handmade polymer-clay miniature 3D stop-motion figurine diorama, "
            "soft studio lighting, subtle fingerprint clay texture, warm pastel miniature props and cozy depth of field."
        ),
        keywords=("클레이", "3d", "피규어", "점토", "clay"),
    ),
    "slamdunk": StylePreset(
        id="slamdunk",
        label_ko="슬램덩크",
        prompt_directive=(
            "Art style: iconic 1990s retro basketball sports comic illustration, crisp dynamic black ink "
            "brushwork, dramatic heroic camera angles, classic halftone screentones, high-energy speedlines, "
            "warm retro 90s sports comic color accents turning cute everyday toddler moments into epic sports drama. "
            "Purely silent visual action — NO written sound effects, NO Japanese katakana/kanji, NO comic lettering."
        ),
        keywords=("슬램덩크", "슬램덩크풍", "농구", "slamdunk", "slam dunk"),
    ),
    "hajime": StylePreset(
        id="hajime",
        label_ko="더파이팅",
        prompt_directive=(
            "Art style: classic 1990s retro boxing action comic illustration, bold expressive ink strokes, "
            "intense dramatic cross-hatching and kinetic impact lines, exaggerated epic determination and comedic "
            "fighting-spirit energy turning cute toddler moments into hilarious dramatic action. "
            "Purely silent visual action — NO written sound effects, NO Japanese katakana/kanji, NO comic lettering."
        ),
        keywords=("더파이팅", "더파이팅풍", "더 파이팅", "복싱", "hajime", "ippo"),
    ),
}

DEFAULT_STYLE_ID = "pastel"

ROBIN_CHARACTER_SHEET = (
    "Character Sheet — Robin (로빈): adorable Korean baby/child with soft round cheeks, "
    "expressive sparkling dark-brown eyes, cheerful rosy blush, and 100% consistent real age, face, and proportions across all panels."
)

NO_TEXT_GUARDRAIL = (
    "STRICT RULE: ABSOLUTELY NO TEXT OF ANY LANGUAGE — NO JAPANESE KATAKANA, NO HIRAGANA, NO KANJI, "
    "NO MANGA ONOMATOPOEIA OR SOUND-EFFECT LETTERS (SFX), NO KOREAN HANGUL, NO ENGLISH WORDS, "
    "NO LETTERS, NO NUMBERS, NO SPEECH BUBBLES, NO SIGNAGE, NO WATERMARKS anywhere inside the illustration. "
    "Express all action and emotion purely through faces, poses, speedlines, and visual effects."
)

REFERENCE_PHOTO_INSTRUCTION = (
    "IMPORTANT CHARACTER & OUTFIT BRIDGE: Use the attached real photo(s) of Robin (로빈) as the strict "
    "identity anchor for Robin's EXACT real age (NEVER age up an infant into an older kid!), face shape, "
    "hairstyle, and clothing/color palette so the cartoon panels flow seamlessly into the real-photo finale. "
    "NEVER trace, copy, or recreate the exact pose, camera framing, or background of the reference photo inside "
    "the cartoon panels — draw completely fresh, expressive, varied-angle story scenes (wide setup, dramatic close-up, "
    "comedic twist) with rich facial expressions and crisp composition."
)


def get_style_preset(style_id: str | None) -> StylePreset:
    if style_id and style_id in STYLE_PRESETS:
        return STYLE_PRESETS[style_id]
    return STYLE_PRESETS[DEFAULT_STYLE_ID]


def detect_style_from_text(text: str) -> str | None:
    """Detect a requested drawing style from Korean/English prompt or feedback text."""
    lowered = text.lower()
    for preset in STYLE_PRESETS.values():
        if any(k in lowered for k in preset.keywords):
            return preset.id
    return None


def build_2x2_grid_prompt(
    panel_prompts: list[str],
    *,
    prop_descriptions: list[str] | None = None,
    has_reference_photos: bool = False,
    style_id: str = DEFAULT_STYLE_ID,
    character_continuity: str | None = None,
) -> str:
    """Build a text-free 2x2 illustration prompt locked to the Robin Character Sheet & chosen style."""
    if len(panel_prompts) != 4:
        raise ValueError("Expected exactly 4 panel prompts")
    preset = get_style_preset(style_id)
    ref_line = f"{REFERENCE_PHOTO_INSTRUCTION}\n\n" if has_reference_photos else ""
    continuity_line = (
        f"LOCKED CHARACTER AGE & OUTFIT (keep 100% identical across all 4 panels — never change age, hairstyle, or clothes between panels): {character_continuity}\n"
        if character_continuity
        else ""
    )
    props_line = ""
    if prop_descriptions:
        props_line = f"\nVault Prop References to weave naturally into the scenes: {', '.join(prop_descriptions)}."

    return (
        f"{ref_line}{ROBIN_CHARACTER_SHEET}\n{continuity_line}{preset.prompt_directive}{props_line}\n\n"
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
    style_id: str = DEFAULT_STYLE_ID,
    character_continuity: str | None = None,
) -> str:
    """Build a text-free single square panel prompt for targeted panel regeneration."""
    preset = get_style_preset(style_id)
    ref_line = f"{REFERENCE_PHOTO_INSTRUCTION}\n\n" if has_reference_photos else ""
    continuity_line = (
        f"LOCKED CHARACTER AGE & OUTFIT: {character_continuity}\n" if character_continuity else ""
    )
    props_line = ""
    if prop_descriptions:
        props_line = f"\nVault Prop References: {', '.join(prop_descriptions)}."
    return (
        f"{ref_line}{ROBIN_CHARACTER_SHEET}\n{continuity_line}{preset.prompt_directive}{props_line}\n\n"
        f"Single square illustration panel: {panel_prompt}\n\n"
        f"{NO_TEXT_GUARDRAIL}"
    )
