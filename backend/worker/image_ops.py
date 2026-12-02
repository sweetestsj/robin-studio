"""Pure-Pillow image utilities: EXIF timestamp, perceptual hash, sharpness, downscaling."""
from __future__ import annotations

import io
import math
from datetime import datetime, timezone

from PIL import Image, ImageOps

# EXIF tag IDs for DateTimeOriginal (36867), DateTimeDigitized (36868), DateTime (306)
_EXIF_DATE_TAGS = (36867, 36868, 306)
_EXIF_SUB_IFD_TAG = 34665

# Precomputed 32x32 -> 8x8 DCT-II basis for fast perceptual hashing (pHash).
_DCT_N = 32
_DCT_LOW = 8
_COS_TABLE = [
    [math.cos(math.pi * (2 * x + 1) * u / (2 * _DCT_N)) for x in range(_DCT_N)]
    for u in range(_DCT_LOW)
]


def _parse_exif_datetime(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip().strip("\x00")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def extract_taken_at(image_bytes: bytes, fallback: datetime) -> datetime:
    """Return photo capture timestamp from EXIF if present, else `fallback`."""
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            exif = img.getexif()
            if exif:
                # Check Exif sub-IFD first (where DateTimeOriginal usually lives)
                sub_ifd = exif.get_ifd(_EXIF_SUB_IFD_TAG)
                for container in (sub_ifd, exif):
                    if not container:
                        continue
                    for tag in _EXIF_DATE_TAGS:
                        parsed = _parse_exif_datetime(container.get(tag))
                        if parsed is not None:
                            return parsed
    except Exception:
        pass
    return fallback if fallback.tzinfo else fallback.replace(tzinfo=timezone.utc)


def compute_phash(image_bytes: bytes) -> str:
    """Compute a 64-bit DCT perceptual hash encoded as a 16-char lowercase hex string."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        img = ImageOps.exif_transpose(img).convert("L")
        small = img.resize((_DCT_N, _DCT_N), Image.Resampling.LANCZOS)
        pixels = list(small.getdata())

    # 2D separable DCT (only top-left 8x8 low-frequency coefficients needed)
    rows = [pixels[r * _DCT_N : (r + 1) * _DCT_N] for r in range(_DCT_N)]

    # 1D DCT along columns for each row -> shape (_DCT_N, _DCT_LOW)
    temp = [
        [
            sum(rows[y][x] * _COS_TABLE[u][x] for x in range(_DCT_N))
            for u in range(_DCT_LOW)
        ]
        for y in range(_DCT_N)
    ]

    # 1D DCT along rows -> shape (_DCT_LOW, _DCT_LOW)
    dct_vals: list[float] = []
    for v in range(_DCT_LOW):
        for u in range(_DCT_LOW):
            val = sum(temp[y][u] * _COS_TABLE[v][y] for y in range(_DCT_N))
            dct_vals.append(val)

    # Exclude DC component (index 0) when computing median threshold
    ac_vals = sorted(dct_vals[1:])
    median = ac_vals[len(ac_vals) // 2]

    bits = 0
    for val in dct_vals:
        bits = (bits << 1) | (1 if val > median else 0)
    return f"{bits:016x}"


def hamming_distance(phash_a: str, phash_b: str) -> int:
    """Return bit-level Hamming distance between two hex perceptual hashes."""
    return (int(phash_a, 16) ^ int(phash_b, 16)).bit_count()


def compute_sharpness(image_bytes: bytes, max_eval_dim: int = 512) -> float:
    """Estimate sharpness via variance of the 3x3 Laplacian on a normalized grayscale image."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        gray = ImageOps.exif_transpose(img).convert("L")
        if max(gray.size) > max_eval_dim:
            gray.thumbnail((max_eval_dim, max_eval_dim), Image.Resampling.LANCZOS)
        w, h = gray.size
        if w < 3 or h < 3:
            return 0.0
        px = list(gray.getdata())

    total = 0.0
    total_sq = 0.0
    count = (w - 2) * (h - 2)
    for y in range(1, h - 1):
        row = y * w
        up = (y - 1) * w
        down = (y + 1) * w
        for x in range(1, w - 1):
            lap = (
                px[up + x]
                + px[down + x]
                + px[row + x - 1]
                + px[row + x + 1]
                - 4 * px[row + x]
            )
            total += lap
            total_sq += lap * lap

    mean = total / count
    variance = (total_sq / count) - (mean * mean)
    return max(0.0, float(variance))


def downscale_image(
    image_bytes: bytes,
    max_dim: int = 1600,
    target_format: str = "JPEG",
    initial_quality: int = 85,
    max_bytes: int = 280_000,
) -> tuple[bytes, int, int, str]:
    """Normalize orientation, resize longest edge to `max_dim`, and encode near ~250 KB.

    Returns `(encoded_bytes, width, height, content_type)`.
    """
    fmt = target_format.upper()
    if fmt not in ("JPEG", "WEBP"):
        raise ValueError(f"Unsupported target_format: {target_format}")
    content_type = "image/jpeg" if fmt == "JPEG" else "image/webp"

    with Image.open(io.BytesIO(image_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGB":
            img = img.convert("RGB")
        if max(img.size) > max_dim:
            img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        width, height = img.size

        quality = initial_quality
        encoded = b""
        while quality >= 55:
            buf = io.BytesIO()
            save_kwargs: dict[str, object] = {"format": fmt, "quality": quality}
            if fmt == "JPEG":
                save_kwargs["optimize"] = True
                save_kwargs["progressive"] = True
            else:
                save_kwargs["method"] = 4
            img.save(buf, **save_kwargs)
            encoded = buf.getvalue()
            if len(encoded) <= max_bytes:
                break
            quality -= 8

    return encoded, width, height, content_type
