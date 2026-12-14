"""Deterministic Pillow 인생네컷 (2x2 & 1x4) pure-photo booth compositor (frame + title + date, no per-photo captions)."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.fonts import font_path

from .frames import DEFAULT_FRAME_ID, PhotoFramePreset, get_frame_preset

LayoutMode = Literal["2x2", "1x4"]


def _round_corners(img: Image.Image, size: tuple[int, int], radius: int) -> Image.Image:
    fitted = ImageOps.fit(img.convert("RGB"), size, method=Image.Resampling.LANCZOS)
    if radius <= 0:
        return fitted.convert("RGBA")
    mask = Image.new("L", size, 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    rgba = fitted.convert("RGBA")
    rgba.putalpha(mask)
    return rgba


def _make_missing_tile(
    size: tuple[int, int],
    preset: PhotoFramePreset,
    *,
    message: str,
    font: ImageFont.FreeTypeFont,
    radius: int,
) -> Image.Image:
    """Render a soft-tone placeholder tile when fewer than 4 matching photos exist."""
    w, h = size
    tile = Image.new("RGB", (w, h), preset.placeholder_bg)
    draw = ImageDraw.Draw(tile)

    # Subtle centered dashed-style inner border
    pad = 22
    draw.rounded_rectangle(
        [pad, pad, w - pad, h - pad],
        radius=max(12, radius - 6),
        outline=preset.outer_border,
        width=3,
    )

    # Wrap short warning text cleanly centered
    words = message.split(" ")
    lines: list[str] = []
    cur = ""
    max_w = w - 80
    for word in words:
        cand = f"{cur} {word}" if cur else word
        if draw.textbbox((0, 0), cand, font=font)[2] <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)

    line_heights = [draw.textbbox((0, 0), ln, font=font)[3] for ln in lines]
    total_h = sum(line_heights) + max(0, len(lines) - 1) * 10
    cy = (h - total_h) // 2
    for idx, ln in enumerate(lines):
        bbox = draw.textbbox((0, 0), ln, font=font)
        lw = bbox[2] - bbox[0]
        draw.text(((w - lw) // 2, cy), ln, font=font, fill=preset.placeholder_ink)
        cy += line_heights[idx] + 10

    return _round_corners(tile, size, radius=radius)


def composite_photo_4cut(
    panels: list[Image.Image | None],
    *,
    frame_id: str = DEFAULT_FRAME_ID,
    layout: LayoutMode = "2x2",
    title_text: str = "로빈네컷",
    date_label: str = "",
    missing_label: str = "적절한 사진이 부족해요",
    fonts_dir: str | Path = "assets/fonts",
) -> bytes:
    """Render a clean Korean 인생네컷 PNG (pure real photos + frame + title + date, zero per-photo captions)."""
    if len(panels) != 4:
        raise ValueError(f"Expected 4 slots, got {len(panels)}")

    preset = get_frame_preset(frame_id)
    jua_title = ImageFont.truetype(str(font_path("jua", fonts_dir)), 52 if layout == "2x2" else 42)
    gaegu_date = ImageFont.truetype(
        str(font_path("gaegu-bold", fonts_dir)), 30 if layout == "2x2" else 26
    )
    jua_missing = ImageFont.truetype(
        str(font_path("jua", fonts_dir)), 28 if layout == "2x2" else 24
    )

    if layout == "2x2":
        canvas_w, canvas_h = 1080, 1350
        margin_x = 58
        top_y = 60
        gutter = 24
        panel_w = (canvas_w - 2 * margin_x - gutter) // 2  # 470
        panel_h = 524  # Classic 4:4.45 portrait booth ratio
        coords = [
            (margin_x, top_y),
            (margin_x + panel_w + gutter, top_y),
            (margin_x, top_y + panel_h + gutter),
            (margin_x + panel_w + gutter, top_y + panel_h + gutter),
        ]
        corner_radius = 10 if preset.film_sprockets else 24
        footer_y = top_y + panel_h * 2 + gutter + 36
    else:
        canvas_w, canvas_h = 640, 1920
        margin_x = 52
        top_y = 54
        gutter = 22
        panel_w = canvas_w - 2 * margin_x
        panel_h = 398
        coords = [(margin_x, top_y + idx * (panel_h + gutter)) for idx in range(4)]
        corner_radius = 8 if preset.film_sprockets else 20
        footer_y = top_y + 4 * panel_h + 3 * gutter + 34

    canvas = Image.new("RGBA", (canvas_w, canvas_h), preset.bg + (255,))
    draw = ImageDraw.Draw(canvas)

    # Outer decorative border
    draw.rounded_rectangle(
        [16, 16, canvas_w - 17, canvas_h - 17],
        radius=16 if preset.film_sprockets else 34,
        outline=preset.outer_border,
        width=4,
    )

    # Subtle 35mm sprocket holes on the sides for Black Film frame
    if preset.film_sprockets:
        hole_w, hole_h = 14, 24
        for hy in range(48, canvas_h - 60, 56):
            draw.rounded_rectangle([24, hy, 24 + hole_w, hy + hole_h], radius=4, fill=(58, 58, 66, 255))
            draw.rounded_rectangle(
                [canvas_w - 24 - hole_w, hy, canvas_w - 24, hy + hole_h],
                radius=4,
                fill=(58, 58, 66, 255),
            )

    # Render all 4 photo slots (real photo OR soft warning placeholder tile)
    for idx, (x, y) in enumerate(coords):
        img = panels[idx]
        if img is not None:
            tile = _round_corners(img, (panel_w, panel_h), radius=corner_radius)
        else:
            tile = _make_missing_tile(
                (panel_w, panel_h),
                preset,
                message=missing_label,
                font=jua_missing,
                radius=corner_radius,
            )
        canvas.alpha_composite(tile, dest=(x, y))
        draw.rounded_rectangle(
            [x, y, x + panel_w - 1, y + panel_h - 1],
            radius=corner_radius,
            outline=preset.slot_border,
            width=3,
        )

    # Clean 인생네컷 bottom footer: accent dot + title on left, date stamp on right
    clean_title = " ".join(title_text.strip().split()) or "로빈네컷"
    max_title_w = canvas_w - 2 * margin_x - 240
    trimmed_title = clean_title
    while trimmed_title and draw.textbbox((0, 0), trimmed_title, font=jua_title)[2] > max_title_w:
        trimmed_title = trimmed_title[:-1]
    if trimmed_title != clean_title:
        trimmed_title = trimmed_title.rstrip() + "…"

    draw.ellipse([margin_x, footer_y + 16, margin_x + 20, footer_y + 36], fill=preset.accent)
    draw.text((margin_x + 32, footer_y), trimmed_title, font=jua_title, fill=preset.title_ink)

    if date_label:
        d_bbox = draw.textbbox((0, 0), date_label, font=gaegu_date)
        d_w = d_bbox[2] - d_bbox[0]
        draw.text(
            (canvas_w - margin_x - d_w, footer_y + 14),
            date_label,
            font=gaegu_date,
            fill=preset.date_ink,
        )

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()
