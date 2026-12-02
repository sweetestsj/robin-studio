"""Deterministic Pillow compositor for 로빈네컷 (2x2 and 1x4 layouts with Gaegu/Jua Hangul)."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.fonts import font_path

LayoutMode = Literal["2x2", "1x4"]

_BG_COLOR = (255, 248, 240)  # Cozy pastel cream
_CARD_BORDER = (244, 214, 222)  # Soft pastel rose border
_FRAME_BORDER = (240, 212, 204)
_HEADER_INK = (90, 59, 59)  # Warm cocoa
_ACCENT_PINK = (255, 138, 168)
_CAPTION_INK = (79, 52, 52)
_DATE_INK = (146, 112, 112)


def split_2x2_grid(grid_bytes: bytes) -> list[Image.Image]:
    """Split a text-free 2x2 grid image into 4 equal panel images [TL, TR, BL, BR]."""
    with Image.open(io.BytesIO(grid_bytes)) as img:
        rgb = ImageOps.exif_transpose(img).convert("RGB")
        w, h = rgb.size
        hw, hh = w // 2, h // 2
        boxes = [
            (0, 0, hw, hh),
            (hw, 0, w, hh),
            (0, hh, hw, h),
            (hw, hh, w, h),
        ]
        return [rgb.crop(box).copy() for box in boxes]


def _round_corners(img: Image.Image, size: tuple[int, int], radius: int) -> Image.Image:
    fitted = ImageOps.fit(img.convert("RGB"), size, method=Image.Resampling.LANCZOS)
    mask = Image.new("L", size, 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    rgba = fitted.convert("RGBA")
    rgba.putalpha(mask)
    return rgba


def _wrap_korean_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int = 2,
) -> list[str]:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return [""]

    lines: list[str] = []
    current = ""
    for ch in cleaned:
        candidate = current + ch
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if bbox[2] - bbox[0] <= max_width or not current:
            current = candidate
        else:
            lines.append(current.strip())
            current = ch
            if len(lines) == max_lines - 1:
                break
    if current and len(lines) < max_lines:
        lines.append(current.strip())

    # Truncate final line with ellipsis if characters remain
    consumed = sum(len(line) for line in lines)
    if consumed < len(cleaned) and lines:
        last = lines[-1]
        while last and draw.textbbox((0, 0), last + "…", font=font)[2] > max_width:
            last = last[:-1]
        lines[-1] = (last or "") + "…"
    return lines


def composite_robin_4cut(
    panels: list[Image.Image],
    captions: list[str],
    *,
    layout: LayoutMode = "2x2",
    header_text: str = "로빈네컷",
    date_label: str = "",
    fonts_dir: str | Path = "assets/fonts",
) -> bytes:
    """Deterministically render a pastel 로빈네컷 PNG with bundled Jua & Gaegu fonts.

    - `layout="2x2"`: 1080x1350 (4:5 portrait)
    - `layout="1x4"`: 640x1920 (classic vertical 4-cut strip)
    """
    if len(panels) != 4:
        raise ValueError(f"Expected 4 panels, got {len(panels)}")
    padded_captions = (list(captions) + ["", "", "", ""])[:4]

    jua_header = ImageFont.truetype(str(font_path("jua", fonts_dir)), 54 if layout == "2x2" else 44)
    gaegu_date = ImageFont.truetype(
        str(font_path("gaegu-bold", fonts_dir)), 30 if layout == "2x2" else 26
    )
    gaegu_caption = ImageFont.truetype(
        str(font_path("gaegu-bold", fonts_dir)), 32 if layout == "2x2" else 28
    )

    if layout == "2x2":
        canvas_w, canvas_h = 1080, 1350
        margin_x = 56
        header_h = 138
        gutter_x = 32
        panel_w = (canvas_w - 2 * margin_x - gutter_x) // 2
        panel_h = panel_w
        caption_h = 88
        row_gap = 24
        coords = [
            (margin_x, header_h),
            (margin_x + panel_w + gutter_x, header_h),
            (margin_x, header_h + panel_h + caption_h + row_gap),
            (margin_x + panel_w + gutter_x, header_h + panel_h + caption_h + row_gap),
        ]
        corner_radius = 28
    else:
        canvas_w, canvas_h = 640, 1920
        margin_x = 52
        header_h = 128
        panel_w = canvas_w - 2 * margin_x
        panel_h = 356
        caption_h = 66
        row_gap = 14
        coords = [
            (margin_x, header_h + idx * (panel_h + caption_h + row_gap)) for idx in range(4)
        ]
        corner_radius = 24

    canvas = Image.new("RGBA", (canvas_w, canvas_h), _BG_COLOR + (255,))
    draw = ImageDraw.Draw(canvas)

    # Subtle rounded outer frame
    draw.rounded_rectangle(
        [18, 18, canvas_w - 19, canvas_h - 19],
        radius=36,
        outline=_CARD_BORDER,
        width=4,
    )

    # Header: pastel pill dot + 로빈네컷 (Jua) + date (Gaegu-Bold)
    draw.ellipse([margin_x, 54, margin_x + 22, 76], fill=_ACCENT_PINK)
    draw.text((margin_x + 34, 42), header_text, font=jua_header, fill=_HEADER_INK)

    if date_label:
        d_bbox = draw.textbbox((0, 0), date_label, font=gaegu_date)
        d_w = d_bbox[2] - d_bbox[0]
        draw.text((canvas_w - margin_x - d_w, 58), date_label, font=gaegu_date, fill=_DATE_INK)

    # Render each panel + rounded border + deterministic Korean caption
    for idx, (x, y) in enumerate(coords):
        rounded = _round_corners(panels[idx], (panel_w, panel_h), radius=corner_radius)
        canvas.alpha_composite(rounded, dest=(x, y))
        draw.rounded_rectangle(
            [x, y, x + panel_w - 1, y + panel_h - 1],
            radius=corner_radius,
            outline=_FRAME_BORDER,
            width=3,
        )

        lines = _wrap_korean_text(draw, padded_captions[idx], gaegu_caption, max_width=panel_w - 16)
        line_y = y + panel_h + 12
        for line in lines:
            l_bbox = draw.textbbox((0, 0), line, font=gaegu_caption)
            l_w = l_bbox[2] - l_bbox[0]
            l_h = l_bbox[3] - l_bbox[1]
            draw.text(
                (x + (panel_w - l_w) // 2, line_y),
                line,
                font=gaegu_caption,
                fill=_CAPTION_INK,
            )
            line_y += l_h + 6

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()
