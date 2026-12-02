"""Hermetic unit tests for pure-Pillow worker image operations."""
from __future__ import annotations

import io
from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageFilter

from worker.image_ops import (
    compute_phash,
    compute_sharpness,
    downscale_image,
    extract_taken_at,
    hamming_distance,
)


def _make_pattern_image(
    size: tuple[int, int] = (400, 300),
    *,
    variant: str = "checker",
    mode: str = "RGB",
    fmt: str = "JPEG",
    blur_radius: float = 0.0,
) -> bytes:
    img = Image.new("RGB", size, (240, 235, 225))
    draw = ImageDraw.Draw(img)
    if variant == "checker":
        for y in range(0, size[1], 20):
            for x in range(0, size[0], 20):
                if ((x // 20) + (y // 20)) % 2 == 0:
                    draw.rectangle([x, y, x + 19, y + 19], fill=(30, 80, 140))
    elif variant == "stripes":
        for x in range(0, size[0], 16):
            color = (200, 50, 60) if (x // 16) % 2 == 0 else (250, 220, 120)
            draw.rectangle([x, 0, x + 15, size[1]], fill=color)
    elif variant == "circle":
        draw.rectangle([0, 0, size[0], size[1] // 2], fill=(20, 30, 60))
        draw.ellipse(
            [size[0] // 4, size[1] // 4, 3 * size[0] // 4, 3 * size[1] // 4],
            fill=(245, 200, 50),
        )
    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    if mode != "RGB":
        img = img.convert(mode)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def test_phash_similar_for_resized_and_distinct_for_different_scenes():
    img_a = _make_pattern_image((600, 400), variant="circle")
    img_a_small = _make_pattern_image((300, 200), variant="circle")
    img_b = _make_pattern_image((600, 400), variant="stripes")

    h_a = compute_phash(img_a)
    h_a_small = compute_phash(img_a_small)
    h_b = compute_phash(img_b)

    assert len(h_a) == 16
    assert hamming_distance(h_a, h_a_small) <= 4
    assert hamming_distance(h_a, h_b) > 12


def test_sharpness_scores_sharp_higher_than_blurred():
    sharp = _make_pattern_image((400, 300), variant="checker", blur_radius=0.0)
    blurred = _make_pattern_image((400, 300), variant="checker", blur_radius=4.0)

    assert compute_sharpness(sharp) > compute_sharpness(blurred) * 3


def test_downscale_image_caps_longest_edge_and_size():
    large = _make_pattern_image((3200, 2400), variant="circle", fmt="PNG")
    encoded, w, h, content_type = downscale_image(large, max_dim=1600, target_format="JPEG")

    assert content_type == "image/jpeg"
    assert max(w, h) == 1600
    assert (w, h) == (1600, 1200)
    assert len(encoded) <= 280_000


def test_downscale_image_handles_rgba_and_webp():
    rgba_png = _make_pattern_image((800, 600), variant="circle", mode="RGBA", fmt="PNG")
    encoded, w, h, content_type = downscale_image(rgba_png, max_dim=1600, target_format="WEBP")

    assert content_type == "image/webp"
    assert (w, h) == (800, 600)
    assert len(encoded) > 0


def test_extract_taken_at_reads_exif_or_uses_fallback():
    fallback = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
    no_exif = _make_pattern_image((100, 100), fmt="PNG")
    assert extract_taken_at(no_exif, fallback=fallback) == fallback

    img = Image.new("RGB", (64, 64), (100, 150, 200))
    exif = img.getexif()
    exif[306] = "2026:03:15 09:30:45"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())

    assert extract_taken_at(buf.getvalue(), fallback=fallback) == datetime(
        2026, 3, 15, 9, 30, 45, tzinfo=timezone.utc
    )
