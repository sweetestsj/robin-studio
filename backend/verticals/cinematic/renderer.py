"""FFmpeg 9:16 H.264+AAC reel renderer with face-aware Ken Burns, xfade, title card, and audio fade."""
from __future__ import annotations

import io
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.fonts import font_path

from .music import MusicTrack, materialize_track_wav

REEL_SIZE = (1080, 1920)


@dataclass(frozen=True)
class SlideInput:
    """A single photo slide with optional normalized face bounding box for Ken Burns focus."""

    image_bytes: bytes
    face_bbox: dict[str, float] | None = None


def _wrap_korean_title(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int = 3,
) -> list[str]:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return ["로빈이의 순간"]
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
    return lines


def render_title_card_png(
    title: str,
    subtitle: str = "",
    date_label: str = "",
    *,
    size: tuple[int, int] = REEL_SIZE,
    fonts_dir: str | Path = "assets/fonts",
) -> bytes:
    """Render a deterministic 9:16 Korean title card PNG using bundled Jua & Pretendard fonts."""
    w, h = size
    scale = w / 1080.0
    img = Image.new("RGB", (w, h), (255, 248, 240))
    draw = ImageDraw.Draw(img)

    # Soft decorative pastel orbs
    draw.ellipse([-int(w * 0.2), -int(h * 0.08), int(w * 0.65), int(h * 0.34)], fill=(255, 232, 238))
    draw.ellipse([int(w * 0.4), int(h * 0.68), int(w * 1.25), int(h * 1.1)], fill=(255, 238, 212))

    # Inner subtle frame
    pad = max(12, int(44 * scale))
    draw.rounded_rectangle(
        [pad, pad, w - pad, h - pad],
        radius=max(16, int(40 * scale)),
        outline=(244, 210, 218),
        width=max(2, int(4 * scale)),
    )

    jua_title = ImageFont.truetype(str(font_path("jua", fonts_dir)), max(24, int(86 * scale)))
    pret_sub = ImageFont.truetype(str(font_path("pretendard", fonts_dir)), max(16, int(40 * scale)))
    pret_date = ImageFont.truetype(
        str(font_path("pretendard-bold", fonts_dir)), max(14, int(32 * scale))
    )

    max_text_w = int(w * 0.78)
    lines = _wrap_korean_title(draw, title, jua_title, max_text_w, max_lines=3)
    line_heights = [draw.textbbox((0, 0), l, font=jua_title)[3] for l in lines]
    gap = max(8, int(20 * scale))
    total_h = sum(line_heights) + max(0, len(lines) - 1) * gap

    start_y = (h - total_h) // 2 - int(40 * scale)

    # Top brand tag
    brand = "로빈스튜디오"
    b_box = draw.textbbox((0, 0), brand, font=pret_date)
    b_w = b_box[2] - b_box[0]
    draw.text(((w - b_w) // 2, start_y - int(96 * scale)), brand, font=pret_date, fill=(235, 120, 148))

    cur_y = start_y
    for idx, line in enumerate(lines):
        l_box = draw.textbbox((0, 0), line, font=jua_title)
        l_w = l_box[2] - l_box[0]
        draw.text(((w - l_w) // 2, cur_y), line, font=jua_title, fill=(79, 52, 52))
        cur_y += line_heights[idx] + gap

    if subtitle:
        s_lines = _wrap_korean_title(draw, subtitle, pret_sub, max_text_w, max_lines=2)
        cur_y += int(24 * scale)
        for s_line in s_lines:
            s_box = draw.textbbox((0, 0), s_line, font=pret_sub)
            s_w = s_box[2] - s_box[0]
            draw.text(((w - s_w) // 2, cur_y), s_line, font=pret_sub, fill=(138, 108, 108))
            cur_y += (s_box[3] - s_box[1]) + max(6, int(12 * scale))

    if date_label:
        d_box = draw.textbbox((0, 0), date_label, font=pret_date)
        d_w = d_box[2] - d_box[0]
        draw.text(((w - d_w) // 2, h - int(180 * scale)), date_label, font=pret_date, fill=(160, 126, 126))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _prepare_slide_image(
    image_bytes: bytes,
    target_size: tuple[int, int],
    face_bbox: dict[str, float] | None,
    out_path: Path,
) -> Path:
    """Fit slide image to `target_size` with face-aware centering for crisp Ken Burns."""
    centering = (0.5, 0.45)
    if face_bbox:
        cx = float(face_bbox.get("x", 0.5)) + float(face_bbox.get("w", 0.0)) / 2.0
        cy = float(face_bbox.get("y", 0.4)) + float(face_bbox.get("h", 0.0)) / 2.0
        centering = (min(max(cx, 0.15), 0.85), min(max(cy, 0.15), 0.85))
    with Image.open(io.BytesIO(image_bytes)) as src:
        fitted = ImageOps.fit(
            ImageOps.exif_transpose(src).convert("RGB"),
            target_size,
            method=Image.Resampling.LANCZOS,
            centering=centering,
        )
        fitted.save(out_path, format="PNG")
    return out_path


def compute_ken_burns_filter(
    index: int,
    *,
    size: tuple[int, int],
    duration: float,
    fps: int,
    face_bbox: dict[str, float] | None = None,
) -> str:
    """Build an FFmpeg face-aware Ken Burns `zoompan` filter string."""
    w, h = size
    frames = max(1, int(round(duration * fps)))
    fx = 0.5
    fy = 0.42
    if face_bbox:
        fx = min(max(float(face_bbox.get("x", 0.5)) + float(face_bbox.get("w", 0.0)) / 2.0, 0.2), 0.8)
        fy = min(max(float(face_bbox.get("y", 0.4)) + float(face_bbox.get("h", 0.0)) / 2.0, 0.2), 0.8)

    # Alternate gentle zoom-in (1.0 -> 1.12) and zoom-out (1.12 -> 1.0) anchored on face
    if index % 2 == 0:
        z_expr = f"1+0.12*(on/{frames})"
    else:
        z_expr = f"1.12-0.12*(on/{frames})"

    x_expr = f"max(0,min(iw-iw/zoom,iw*{fx:.3f}-(iw/zoom)/2))"
    y_expr = f"max(0,min(ih-ih/zoom,ih*{fy:.3f}-(ih/zoom)/2))"
    return (
        f"scale={w}:{h},setsar=1,"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={w}x{h}:fps={fps},"
        f"format=yuv420p"
    )


def render_cinematic_reel(
    slides: list[SlideInput],
    *,
    title: str,
    subtitle: str = "",
    date_label: str = "",
    track: MusicTrack,
    fonts_dir: str | Path = "assets/fonts",
    resolution: tuple[int, int] = REEL_SIZE,
    fps: int = 24,
    title_duration: float = 2.0,
    clip_duration: float | None = None,
    transition_duration: float = 0.5,
    include_title_card: bool = False,
) -> bytes:
    """Render a 10–15s 9:16 H.264+AAC MP4 reel with FFmpeg (smooth fade-in + Ken Burns + xfade + audio fade)."""
    if not slides:
        raise ValueError("At least 1 slide is required to render a cinematic reel")

    # Auto-tune per-slide duration so 5-7 photos land cleanly inside 10.5-14.5 seconds
    n_slides = len(slides)
    effective_title_dur = title_duration if include_title_card else 0.0
    n_transitions = n_slides if include_title_card else max(0, n_slides - 1)
    if clip_duration is None:
        target_total = 12.0 if n_slides <= 5 else (13.2 if n_slides == 6 else 14.2)
        clip_duration = max(
            1.6,
            (target_total - effective_title_dur + n_transitions * transition_duration) / n_slides,
        )

    total_duration = effective_title_dur + n_slides * clip_duration - n_transitions * transition_duration
    w, h = resolution

    with tempfile.TemporaryDirectory(prefix="robin-cine-") as tmp:
        tmp_dir = Path(tmp)

        # 1. Optional Korean title card PNG (disabled by default for direct smooth photo fade-in)
        title_path: Path | None = None
        if include_title_card:
            title_path = tmp_dir / "00_title.png"
            title_path.write_bytes(
                render_title_card_png(
                    title,
                    subtitle=subtitle,
                    date_label=date_label,
                    size=resolution,
                    fonts_dir=fonts_dir,
                )
            )

        # 2. Face-aware fitted slide PNGs
        slide_paths: list[Path] = []
        for idx, slide in enumerate(slides):
            p = _prepare_slide_image(
                slide.image_bytes,
                resolution,
                slide.face_bbox,
                tmp_dir / f"slide_{idx:02d}.png",
            )
            slide_paths.append(p)

        # 3. CC0 background music WAV
        audio_path = materialize_track_wav(
            track,
            duration_seconds=total_duration + 0.5,
            out_path=tmp_dir / "bgm.wav",
        )

        # 4. Build FFmpeg inputs + filter_complex
        cmd: list[str] = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
        if include_title_card and title_path is not None:
            cmd.extend(["-loop", "1", "-t", f"{title_duration:.2f}", "-i", str(title_path)])
        for sp in slide_paths:
            cmd.extend(["-i", str(sp)])
        audio_input_idx = (1 if include_title_card else 0) + n_slides
        cmd.extend(["-i", str(audio_path)])

        filter_parts: list[str] = []
        video_labels: list[str] = []

        if include_title_card:
            filter_parts.append(
                f"[0:v]scale={w}:{h},setsar=1,fps={fps},format=yuv420p[v_title]"
            )
            video_labels.append("v_title")

        # Photo streams with face-aware Ken Burns
        input_offset = 1 if include_title_card else 0
        for idx, slide in enumerate(slides):
            kb = compute_ken_burns_filter(
                idx,
                size=resolution,
                duration=clip_duration,
                fps=fps,
                face_bbox=slide.face_bbox,
            )
            # Smooth fade-in directly on the opening photo when there is no cover card
            if idx == 0 and not include_title_card:
                kb = f"{kb},fade=t=in:st=0:d=0.6"
            label = f"vs{idx}"
            filter_parts.append(f"[{idx + input_offset}:v]{kb}[{label}]")
            video_labels.append(label)

        # Chain theme-matched xfade transitions across all video streams
        if len(video_labels) == 1:
            v_fade_out = max(0.1, total_duration - 0.6)
            filter_parts.append(
                f"[{video_labels[0]}]fade=t=out:st={v_fade_out:.2f}:d=0.6[vout]"
            )
        else:
            prev_label = video_labels[0]
            current_offset = (
                (title_duration if include_title_card else clip_duration) - transition_duration
            )
            for idx in range(1, len(video_labels)):
                is_last = idx == len(video_labels) - 1
                out_label = "vmerged" if is_last else f"xf{idx}"
                filter_parts.append(
                    f"[{prev_label}][{video_labels[idx]}]xfade=transition={track.xfade_transition}"
                    f":duration={transition_duration:.2f}:offset={max(0.1, current_offset):.2f}[{out_label}]"
                )
                prev_label = out_label
                current_offset += clip_duration - transition_duration
            v_fade_out = max(0.1, total_duration - 0.6)
            filter_parts.append(
                f"[vmerged]fade=t=out:st={v_fade_out:.2f}:d=0.6[vout]"
            )

        # Audio fade-in & fade-out
        fade_out_start = max(0.2, total_duration - 1.2)
        filter_parts.append(
            f"[{audio_input_idx}:a]atrim=0:{total_duration:.2f},"
            f"afade=t=in:st=0:d=0.8,"
            f"afade=t=out:st={fade_out_start:.2f}:d=1.2[aout]"
        )

        out_mp4 = tmp_dir / "reel.mp4"
        cmd.extend(
            [
                "-filter_complex",
                ";".join(filter_parts),
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(out_mp4),
            ]
        )

        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg reel render failed: {result.stderr.strip()}")
        return out_mp4.read_bytes()
