"""Deterministic 1080x1350 Pillow compositor for 카드뉴스 using Pretendard & Jua."""
from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.fonts import font_path

CARD_SIZE = (1080, 1350)


def _face_aware_fit(
    img: Image.Image,
    target_size: tuple[int, int],
    face_bbox: dict[str, float] | None = None,
) -> Image.Image:
    """Center-crop to `target_size`, biasing the crop toward `face_bbox` when present."""
    centering = (0.5, 0.42)
    if face_bbox:
        cx = float(face_bbox.get("x", 0.5)) + float(face_bbox.get("w", 0.0)) / 2.0
        cy = float(face_bbox.get("y", 0.4)) + float(face_bbox.get("h", 0.0)) / 2.0
        centering = (min(max(cx, 0.1), 0.9), min(max(cy, 0.1), 0.85))
    return ImageOps.fit(img.convert("RGB"), target_size, method=Image.Resampling.LANCZOS, centering=centering)


def _wrap_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int,
) -> list[str]:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return []
    lines: list[str] = []
    cur = ""
    for ch in cleaned:
        cand = cur + ch
        if draw.textbbox((0, 0), cand, font=font)[2] <= max_width or not cur:
            cur = cand
        else:
            lines.append(cur.strip())
            cur = ch
            if len(lines) == max_lines - 1:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur.strip())
    consumed = sum(len(l) for l in lines)
    if consumed < len(cleaned) and lines:
        last = lines[-1]
        while last and draw.textbbox((0, 0), last + "…", font=font)[2] > max_width:
            last = last[:-1]
        lines[-1] = (last or "") + "…"
    return lines


def _build_bottom_scrim(size: tuple[int, int], scrim_height: int = 520) -> Image.Image:
    w, h = size
    scrim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(scrim)
    start_y = max(0, h - scrim_height)
    for y in range(start_y, h):
        ratio = (y - start_y) / max(1, scrim_height)
        alpha = int(210 * (ratio ** 1.45))
        draw.line([(0, y), (w, y)], fill=(38, 24, 26, alpha))
    return scrim


def composite_card_news(
    photo_bytes: bytes,
    *,
    headline: str,
    subtext: str = "",
    badge: str = "로빈의 하루",
    date_label: str = "",
    stylized: bool = False,
    face_bbox: dict[str, float] | None = None,
    fonts_dir: str | Path = "assets/fonts",
) -> bytes:
    """Deterministically render a 1080x1350 Korean SNS card PNG with Pretendard & Jua."""
    with Image.open(io.BytesIO(photo_bytes)) as src:
        fitted = _face_aware_fit(ImageOps.exif_transpose(src), CARD_SIZE, face_bbox=face_bbox)

    canvas = fitted.convert("RGBA")
    canvas.alpha_composite(_build_bottom_scrim(CARD_SIZE, scrim_height=540))
    draw = ImageDraw.Draw(canvas)

    jua_badge = ImageFont.truetype(str(font_path("jua", fonts_dir)), 32)
    jua_headline = ImageFont.truetype(str(font_path("jua", fonts_dir)), 68)
    pretendard_sub = ImageFont.truetype(str(font_path("pretendard", fonts_dir)), 34)
    pretendard_bold = ImageFont.truetype(str(font_path("pretendard-bold", fonts_dir)), 28)

    margin_x = 64

    # Top-left pastel pill badge
    pill_text = f"{badge} · 일러스트" if stylized else badge
    b_box = draw.textbbox((0, 0), pill_text, font=jua_badge)
    pill_w = (b_box[2] - b_box[0]) + 44
    pill_h = (b_box[3] - b_box[1]) + 24
    draw.rounded_rectangle(
        [margin_x, 56, margin_x + pill_w, 56 + pill_h],
        radius=pill_h // 2,
        fill=(255, 248, 240, 232),
    )
    draw.text((margin_x + 22, 64), pill_text, font=jua_badge, fill=(90, 59, 59, 255))

    # Top-right date label
    if date_label:
        d_box = draw.textbbox((0, 0), date_label, font=pretendard_bold)
        d_w = d_box[2] - d_box[0]
        draw.text(
            (CARD_SIZE[0] - margin_x - d_w, 68),
            date_label,
            font=pretendard_bold,
            fill=(255, 250, 245, 235),
        )

    # Bottom typography block (headline + subtext)
    max_text_w = CARD_SIZE[0] - 2 * margin_x
    headline_lines = _wrap_lines(draw, headline, jua_headline, max_text_w, max_lines=2)
    sub_lines = _wrap_lines(draw, subtext, pretendard_sub, max_text_w, max_lines=2)

    # Compute total block height from bottom up
    h_heights = [draw.textbbox((0, 0), l, font=jua_headline)[3] for l in headline_lines]
    s_heights = [draw.textbbox((0, 0), l, font=pretendard_sub)[3] for l in sub_lines]
    block_h = (
        sum(h_heights)
        + max(0, len(h_heights) - 1) * 14
        + (24 if sub_lines else 0)
        + sum(s_heights)
        + max(0, len(s_heights) - 1) * 10
    )
    cur_y = CARD_SIZE[1] - 88 - block_h

    # Pastel accent bar above headline
    draw.rounded_rectangle(
        [margin_x, cur_y - 24, margin_x + 76, cur_y - 16],
        radius=4,
        fill=(255, 158, 181, 255),
    )

    for idx, line in enumerate(headline_lines):
        draw.text((margin_x, cur_y), line, font=jua_headline, fill=(255, 255, 255, 255))
        cur_y += h_heights[idx] + 14

    if sub_lines:
        cur_y += 10
        for idx, line in enumerate(sub_lines):
            draw.text((margin_x, cur_y), line, font=pretendard_sub, fill=(255, 242, 238, 235))
            cur_y += s_heights[idx] + 10

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()
