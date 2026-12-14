"""Korean 인생네컷 (Life4Cut) photo-booth frame presets."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PhotoFramePreset:
    id: str
    label_ko: str
    label_en: str
    bg: tuple[int, int, int]
    outer_border: tuple[int, int, int]
    slot_border: tuple[int, int, int]
    title_ink: tuple[int, int, int]
    date_ink: tuple[int, int, int]
    accent: tuple[int, int, int]
    placeholder_bg: tuple[int, int, int]
    placeholder_ink: tuple[int, int, int]
    film_sprockets: bool = False
    keywords: tuple[str, ...] = ()


FRAME_PRESETS: dict[str, PhotoFramePreset] = {
    "cream": PhotoFramePreset(
        id="cream",
        label_ko="파스텔 크림",
        label_en="Pastel Cream",
        bg=(255, 248, 240),
        outer_border=(244, 214, 222),
        slot_border=(240, 212, 204),
        title_ink=(86, 56, 56),
        date_ink=(148, 114, 114),
        accent=(255, 138, 168),
        placeholder_bg=(255, 238, 234),
        placeholder_ink=(154, 112, 112),
        keywords=("크림", "파스텔", "cream", "pastel"),
    ),
    "black_film": PhotoFramePreset(
        id="black_film",
        label_ko="블랙 필름",
        label_en="Black Film",
        bg=(24, 24, 28),
        outer_border=(52, 52, 60),
        slot_border=(62, 62, 70),
        title_ink=(250, 248, 244),
        date_ink=(178, 178, 188),
        accent=(255, 152, 178),
        placeholder_bg=(40, 40, 48),
        placeholder_ink=(196, 196, 208),
        film_sprockets=True,
        keywords=("블랙", "필름", "검정", "흑백", "black", "film"),
    ),
    "pink": PhotoFramePreset(
        id="pink",
        label_ko="핑크 부스",
        label_en="Pink Booth",
        bg=(255, 232, 240),
        outer_border=(255, 184, 206),
        slot_border=(255, 196, 214),
        title_ink=(112, 48, 72),
        date_ink=(168, 96, 122),
        accent=(255, 112, 154),
        placeholder_bg=(255, 218, 230),
        placeholder_ink=(156, 86, 112),
        keywords=("핑크", "분홍", "pink"),
    ),
    "sky": PhotoFramePreset(
        id="sky",
        label_ko="스카이 블루",
        label_en="Sky Blue",
        bg=(232, 244, 255),
        outer_border=(176, 214, 246),
        slot_border=(188, 220, 248),
        title_ink=(44, 76, 110),
        date_ink=(96, 132, 168),
        accent=(106, 176, 242),
        placeholder_bg=(216, 236, 252),
        placeholder_ink=(86, 122, 156),
        keywords=("스카이", "블루", "하늘", "파랑", "sky", "blue"),
    ),
    "minimal_white": PhotoFramePreset(
        id="minimal_white",
        label_ko="미니멀 화이트",
        label_en="Minimal White",
        bg=(255, 255, 255),
        outer_border=(230, 230, 234),
        slot_border=(236, 236, 240),
        title_ink=(46, 46, 52),
        date_ink=(130, 130, 140),
        accent=(255, 138, 168),
        placeholder_bg=(245, 245, 248),
        placeholder_ink=(126, 126, 136),
        keywords=("화이트", "미니멀", "흰색", "폴라로이드", "white", "minimal", "polaroid"),
    ),
}

DEFAULT_FRAME_ID = "cream"


def get_frame_preset(frame_id: str | None) -> PhotoFramePreset:
    if frame_id and frame_id in FRAME_PRESETS:
        return FRAME_PRESETS[frame_id]
    return FRAME_PRESETS[DEFAULT_FRAME_ID]


def detect_frame_from_text(text: str) -> str | None:
    lowered = text.lower()
    for preset in FRAME_PRESETS.values():
        if any(k in lowered for k in preset.keywords):
            return preset.id
    return None
