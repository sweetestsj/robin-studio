"""Hermetic FFmpeg smoke and unit tests for Vertical 3 — 시네마틱."""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from PIL import Image

from app.feedback_router import classify_feedback
from verticals.base import VerticalContext
from verticals.cinematic import (
    REEL_SIZE,
    CinematicHandler,
    SlideInput,
    compute_ken_burns_filter,
    render_cinematic_reel,
    render_title_card_png,
    select_track,
)
from verticals.vault_query import InMemoryVaultQuery, VaultCandidate

FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _fixture_png(color: tuple[int, int, int], size: tuple[int, int] = (360, 640)) -> bytes:
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _ffprobe_info(mp4_bytes: bytes) -> dict:
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        f.write(mp4_bytes)
        f.flush()
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                f.name,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(proc.stdout)


def test_select_track_matches_korean_mood_and_cycles():
    t_calm = select_track("바닷가에서 잔잔하고 감성적인 하루")
    assert t_calm.mood == "calm"

    t_playful = select_track("놀이터에서 신나게 뛰어논 날")
    assert t_playful.mood == "playful"

    t_next = select_track("배경음악 바꿔줘", exclude_ids={t_playful.id})
    assert t_next.id != t_playful.id


def test_render_title_card_png_1080x1920():
    png = render_title_card_png(
        "로빈이의 첫 바닷가 여행",
        subtitle="잔잔한 바람 · 5장의 추억",
        date_label="2026.08.15",
        size=REEL_SIZE,
        fonts_dir=FONTS_DIR,
    )
    with Image.open(io.BytesIO(png)) as img:
        assert img.format == "PNG"
        assert img.size == (1080, 1920)


def test_compute_ken_burns_filter_uses_face_bbox():
    flt = compute_ken_burns_filter(
        0,
        size=(1080, 1920),
        duration=2.4,
        fps=24,
        face_bbox={"x": 0.6, "y": 0.2, "w": 0.2, "h": 0.2},
    )
    assert "zoompan=" in flt
    assert "iw*0.700" in flt
    assert "ih*0.300" in flt


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_ffmpeg_renders_10_to_15s_h264_aac_mp4_reel():
    colors = [
        (255, 190, 200),
        (190, 230, 215),
        (255, 220, 175),
        (210, 200, 250),
        (195, 225, 255),
    ]
    slides = [
        SlideInput(
            image_bytes=_fixture_png(c),
            face_bbox={"x": 0.3, "y": 0.25, "w": 0.3, "h": 0.3},
        )
        for c in colors
    ]
    track = select_track("봄 소풍 베스트 컷 모음")

    mp4_bytes = render_cinematic_reel(
        slides,
        title="봄 소풍 하이라이트",
        subtitle="햇살 소풍 · 5장의 추억",
        date_label="2026.04.20",
        track=track,
        fonts_dir=FONTS_DIR,
        resolution=(360, 640),
        fps=12,
    )
    assert len(mp4_bytes) > 10_000

    info = _ffprobe_info(mp4_bytes)
    streams = info["streams"]
    video_streams = [s for s in streams if s["codec_type"] == "video"]
    audio_streams = [s for s in streams if s["codec_type"] == "audio"]
    assert len(video_streams) == 1
    assert len(audio_streams) == 1
    assert video_streams[0]["codec_name"] == "h264"
    assert video_streams[0]["width"] == 360
    assert video_streams[0]["height"] == 640
    assert audio_streams[0]["codec_name"] == "aac"

    duration = float(info["format"]["duration"])
    assert 10.0 <= duration <= 15.0


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_cinematic_handler_draft_text_edit_swap_music_and_swap_photo():
    vault = InMemoryVaultQuery(
        [
            VaultCandidate(
                asset_id=i,
                drive_file_id=f"drv_{i}",
                s3_key=f"vault/photos/2026/05/drv_{i}.jpg",
                source_type="photo",
                tags=["로빈", "바다", "여행"],
                face_bbox={"x": 0.35, "y": 0.25, "w": 0.3, "h": 0.3},
                image_bytes=_fixture_png(((i * 37) % 255, (i * 71) % 255, 200), size=(270, 480)),
            )
            for i in range(1, 11)
        ]
    )
    handler = CinematicHandler(vault=vault, photo_count=5, resolution=(270, 480), fps=10)
    ctx = VerticalContext(fonts_dir=str(FONTS_DIR), session_id="cine1", version=1)

    v1 = handler.generate_draft("로빈이의 첫 바닷가 여행, 잔잔하게", ctx)
    assert v1.media_type == "video/mp4"
    assert v1.media_bytes is not None and len(v1.media_bytes) > 5_000
    assert len(v1.spec["asset_ids"]) == 5
    first_track = v1.spec["track_id"]

    # Text edit keeps same track & photos
    d_text = classify_feedback("타이틀 문구를 '우리 로빈 첫 바다'로 바꿔줘")
    v2 = handler.apply_feedback(
        "로빈이의 첫 바닷가 여행", v1.spec, "타이틀 문구를 '우리 로빈 첫 바다'로 바꿔줘", d_text, ctx
    )
    assert v2.spec["title"] == "우리 로빈 첫 바다"
    assert v2.spec["track_id"] == first_track
    assert v2.spec["asset_ids"] == v1.spec["asset_ids"]

    # Swap music picks a different CC0 track
    d_music = classify_feedback("배경음악 더 신나게 바꿔줘")
    v3 = handler.apply_feedback(
        "로빈이의 첫 바닷가 여행", v2.spec, "배경음악 더 신나게 바꿔줘", d_music, ctx
    )
    assert v3.spec["track_id"] != first_track

    # Swap photos selects the remaining 5 Vault assets
    d_photo = classify_feedback("사진 몇 장 교체해줘")
    v4 = handler.apply_feedback(
        "로빈이의 첫 바닷가 여행", v3.spec, "사진 몇 장 교체해줘", d_photo, ctx
    )
    assert set(v4.spec["asset_ids"]).isdisjoint(set(v1.spec["asset_ids"]))


def test_cinematic_excludes_unrelated_baekil_photos_for_eating_prompt():
    vault = InMemoryVaultQuery(
        [
            VaultCandidate(1, "d1", "k1", "photo", tags=["로빈", "백일", "100-day", "가족"], mood="happy"),
            VaultCandidate(2, "d2", "k2", "photo", tags=["로빈", "백일", "baekil", "케이크"], mood="happy"),
            VaultCandidate(3, "d3", "k3", "photo", tags=["로빈", "이유식", "eating", "spoon"], mood="happy"),
            VaultCandidate(4, "d4", "k4", "photo", tags=["로빈", "간식", "food", "snack"], mood="joyful"),
            VaultCandidate(5, "d5", "k5", "photo", tags=["로빈", "딸기", "fruit", "eating"], mood="smiling"),
            VaultCandidate(6, "d6", "k6", "photo", tags=["로빈", "밥", "meal", "highchair"], mood="happy"),
            VaultCandidate(7, "d7", "k7", "photo", tags=["로빈", "아이스크림", "snack", "food"], mood="playful"),
        ]
    )
    handler = CinematicHandler(vault=vault, photo_count=5)
    _, asset_ids = handler._select_slides("먹는거를 좋아하는 로빈이")
    assert len(asset_ids) == 5
    assert 1 not in asset_ids and 2 not in asset_ids
    assert set(asset_ids) == {3, 4, 5, 6, 7}

