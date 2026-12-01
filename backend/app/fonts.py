"""Bundled Korean fonts (all SIL OFL). Used by deterministic compositors."""
from pathlib import Path

FONTS = {
    "gaegu": "Gaegu-Regular.ttf",
    "gaegu-bold": "Gaegu-Bold.ttf",
    "jua": "Jua-Regular.ttf",
    "pretendard": "Pretendard-Regular.otf",
    "pretendard-bold": "Pretendard-Bold.otf",
}


def font_path(name: str, fonts_dir: str | Path) -> Path:
    path = Path(fonts_dir) / FONTS[name]
    if not path.is_file():
        raise FileNotFoundError(path)
    return path
