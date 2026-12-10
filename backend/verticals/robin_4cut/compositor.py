"""Deterministic Pillow compositor for 로빈네컷 (2x2 and 1x4 layouts with Jua/Gaegu Hangul & speech bubbles)."""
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


def _measure_w(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0])


def _wrap_korean_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int = 2,
) -> list[str]:
    """Word-boundary-aware wrapping with balanced 2-line breaks."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return [""]
    if _measure_w(draw, cleaned, font) <= max_width:
        return [cleaned]

    words = cleaned.split(" ")
    if max_lines == 2 and len(words) >= 2:
        best_pair: tuple[str, str] | None = None
        best_cost = float("inf")
        for k in range(1, len(words)):
            l1 = " ".join(words[:k])
            l2 = " ".join(words[k:])
            w1 = _measure_w(draw, l1, font)
            w2 = _measure_w(draw, l2, font)
            if w1 <= max_width and w2 <= max_width:
                cost = float(abs(w1 - w2))
                if l1[-1] in "!?.,·~":
                    cost -= max_width * 0.25
                if cost < best_cost:
                    best_cost = cost
                    best_pair = (l1, l2)
        if best_pair is not None:
            return [best_pair[0], best_pair[1]]

    lines: list[str] = []
    current = ""
    for ch in cleaned:
        candidate = current + ch
        if _measure_w(draw, candidate, font) <= max_width or not current:
            current = candidate
        else:
            lines.append(current.strip())
            current = ch
            if len(lines) == max_lines - 1:
                break
    if current and len(lines) < max_lines:
        lines.append(current.strip())

    consumed = sum(len(line) for line in lines)
    if consumed < len(cleaned) and lines:
        last = lines[-1]
        while last and _measure_w(draw, last + "…", font) > max_width:
            last = last[:-1]
        lines[-1] = (last or "") + "…"
    return lines


def _draw_speech_bubble(
    canvas: Image.Image,
    text: str,
    *,
    panel_x: int,
    panel_y: int,
    panel_w: int,
    font: ImageFont.FreeTypeFont,
    side: str = "right",
) -> None:
    """Draw a crisp comic speech bubble with warm cocoa outline and tail in an upper corner of the panel."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return
    draw = ImageDraw.Draw(canvas)
    max_text_w = int(panel_w * 0.56)
    trimmed = cleaned
    while trimmed and _measure_w(draw, trimmed, font) > max_text_w:
        trimmed = trimmed[:-1]
    if not trimmed:
        return

    t_box = draw.textbbox((0, 0), trimmed, font=font)
    tw = t_box[2] - t_box[0]
    th = t_box[3] - t_box[1]
    pad_x, pad_y = 20, 11
    bw = tw + pad_x * 2
    bh = th + pad_y * 2
    margin = 16

    if side == "left":
        bx = panel_x + margin
        tail = [
            (bx + int(bw * 0.62), panel_y + margin + bh - 3),
            (bx + int(bw * 0.78), panel_y + margin + bh - 3),
            (bx + int(bw * 0.84), panel_y + margin + bh + 14),
        ]
    else:
        bx = panel_x + panel_w - margin - bw
        tail = [
            (bx + int(bw * 0.22), panel_y + margin + bh - 3),
            (bx + int(bw * 0.38), panel_y + margin + bh - 3),
            (bx + int(bw * 0.16), panel_y + margin + bh + 14),
        ]
    by = panel_y + margin

    # Soft drop shadow
    draw.rounded_rectangle(
        [bx + 2, by + 3, bx + bw + 2, by + bh + 3],
        radius=bh // 2,
        fill=(79, 52, 52, 48),
    )
    # Bubble body + outline
    draw.rounded_rectangle(
        [bx, by, bx + bw, by + bh],
        radius=bh // 2,
        fill=(255, 255, 255, 246),
        outline=_HEADER_INK + (255,),
        width=3,
    )
    # Pointer tail (fill + outer strokes)
    draw.polygon(tail, fill=(255, 255, 255, 246))
    draw.line([tail[0], tail[2], tail[1]], fill=_HEADER_INK + (255,), width=3)

    # Crisp centered text inside bubble
    tx = bx + (bw - tw) // 2 - t_box[0]
    ty = by + (bh - th) // 2 - t_box[1]
    draw.text((tx, ty), trimmed, font=font, fill=_CAPTION_INK + (255,))


def composite_robin_4cut(
    panels: list[Image.Image],
    captions: list[str],
    *,
    layout: LayoutMode = "2x2",
    header_text: str = "로빈네컷",
    date_label: str = "",
    bubbles: list[str] | None = None,
    bubble_sides: list[str] | None = None,
    fonts_dir: str | Path = "assets/fonts",
) -> bytes:
    """Deterministically render a pastel 로빈네컷 PNG with bundled Jua & Gaegu fonts.

    - `layout="2x2"`: 1080x1350 (4:5 portrait)
    - `layout="1x4"`: 640x1920 (classic vertical 4-cut strip)
    """
    if len(panels) != 4:
        raise ValueError(f"Expected 4 panels, got {len(panels)}")
    padded_captions = (list(captions) + ["", "", "", ""])[:4]
    padded_bubbles = (list(bubbles or []) + ["", "", "", ""])[:4]
    padded_sides = (list(bubble_sides or []) + ["right", "left", "right", "left"])[:4]

    jua_header = ImageFont.truetype(str(font_path("jua", fonts_dir)), 54 if layout == "2x2" else 44)
    gaegu_date = ImageFont.truetype(
        str(font_path("gaegu-bold", fonts_dir)), 30 if layout == "2x2" else 26
    )
    jua_caption = ImageFont.truetype(
        str(font_path("jua", fonts_dir)), 38 if layout == "2x2" else 30
    )
    jua_bubble = ImageFont.truetype(
        str(font_path("jua", fonts_dir)), 28 if layout == "2x2" else 24
    )

    if layout == "2x2":
        canvas_w, canvas_h = 1080, 1350
        margin_x = 56
        header_h = 114
        gutter_x = 32
        panel_w = (canvas_w - 2 * margin_x - gutter_x) // 2
        panel_h = 476
        caption_h = 74
        row_gap = 16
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
        header_h = 124
        panel_w = canvas_w - 2 * margin_x
        panel_h = 358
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
    draw.ellipse([margin_x, 48, margin_x + 22, 70], fill=_ACCENT_PINK)
    draw.text((margin_x + 34, 36), header_text, font=jua_header, fill=_HEADER_INK)

    if date_label:
        d_bbox = draw.textbbox((0, 0), date_label, font=gaegu_date)
        d_w = d_bbox[2] - d_bbox[0]
        draw.text((canvas_w - margin_x - d_w, 52), date_label, font=gaegu_date, fill=_DATE_INK)

    # Render each panel + rounded border + optional speech bubble + crisp Jua caption
    for idx, (x, y) in enumerate(coords):
        rounded = _round_corners(panels[idx], (panel_w, panel_h), radius=corner_radius)
        canvas.alpha_composite(rounded, dest=(x, y))
        draw.rounded_rectangle(
            [x, y, x + panel_w - 1, y + panel_h - 1],
            radius=corner_radius,
            outline=_FRAME_BORDER,
            width=3,
        )

        if padded_bubbles[idx]:
            _draw_speech_bubble(
                canvas,
                padded_bubbles[idx],
                panel_x=x,
                panel_y=y,
                panel_w=panel_w,
                font=jua_bubble,
                side=padded_sides[idx],
            )

        lines = _wrap_korean_text(draw, padded_captions[idx], jua_caption, max_width=panel_w - 12)
        line_y = y + panel_h + 12
        for line in lines:
            l_bbox = draw.textbbox((0, 0), line, font=jua_caption)
            l_w = l_bbox[2] - l_bbox[0]
            l_h = l_bbox[3] - l_bbox[1]
            draw.text(
                (x + (panel_w - l_w) // 2, line_y),
                line,
                font=jua_caption,
                fill=_CAPTION_INK,
            )
            line_y += l_h + 6

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()
