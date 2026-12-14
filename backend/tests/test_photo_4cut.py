"""Hermetic tests for Vertical — 로빈네컷 (photo_4cut pure real-photo 인생네컷 curation)."""
from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.feedback_router import classify_feedback
from app.main import create_app
from verticals.base import NoMatchingPhotoError, VerticalContext
from verticals.photo_4cut import (
    FallbackPhotoCurator,
    PhotoCurationResult,
    PhotoFourCutHandler,
    composite_photo_4cut,
)
from verticals.vault_query import InMemoryVaultQuery, VaultCandidate

FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _solid_jpeg(color: tuple[int, int, int], size: tuple[int, int] = (720, 960)) -> bytes:
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


def _vault_with_photos(count: int = 6) -> InMemoryVaultQuery:
    palette = [
        (250, 200, 210),
        (200, 235, 220),
        (250, 225, 185),
        (215, 205, 250),
        (195, 225, 250),
        (240, 210, 195),
    ]
    return InMemoryVaultQuery(
        [
            VaultCandidate(
                asset_id=i + 1,
                drive_file_id=f"drv_{i + 1}",
                s3_key=f"vault/photos/p{i + 1}.jpg",
                source_type="photo",
                tags=["로빈", "먹방", "딸기", "eating"],
                mood="행복",
                caption=f"Baby Robin smiling while eating strawberries shot {i + 1}",
                face_bbox={"x": 0.3, "y": 0.2, "w": 0.35, "h": 0.3},
                image_bytes=_solid_jpeg(palette[i % len(palette)]),
            )
            for i in range(count)
        ]
    )


def test_composite_photo_4cut_2x2_and_missing_tile():
    panels = [
        Image.new("RGB", (540, 600), (240, 200, 210)),
        Image.new("RGB", (540, 600), (200, 235, 220)),
        Image.new("RGB", (540, 600), (250, 225, 185)),
        None,
    ]
    png = composite_photo_4cut(
        panels,
        frame_id="black_film",
        layout="2x2",
        title_text="로빈이의 먹방 모음",
        date_label="2026.12.14",
        fonts_dir=FONTS_DIR,
    )
    with Image.open(io.BytesIO(png)) as img:
        assert img.format == "PNG"
        assert img.size == (1080, 1350)


def test_photo_4cut_allows_2_to_3_matches_with_soft_warning_and_zero_cost_slot_swap():
    class PartialCurator(FallbackPhotoCurator):
        def curate(self, prompt, *, candidate_photos, candidate_metadata, max_photos=4, language="ko"):
            return PhotoCurationResult(
                selected_indices=[0, 1, 2],
                title="로빈이의 먹방",
                date_label="2026.12.14",
            )

    handler = PhotoFourCutHandler(vault=_vault_with_photos(6), curator=PartialCurator())
    ctx = VerticalContext(fonts_dir=str(FONTS_DIR), session_id="p4-1", version=1)

    v1 = handler.generate_draft("로빈이는 먹는거를 좋아해", ctx)
    assert v1.spec["matched_count"] == 3
    assert v1.spec["asset_ids"][3] is None
    assert v1.spec["warning"] and "적절한 사진이 3장" in v1.spec["warning"]

    # 1-tap $0 per-slot swap fills empty slot 4 and clears the warning!
    d_swap4 = classify_feedback("4번 사진 바꿔줘")
    v2 = handler.apply_feedback("로빈이는 먹는거를 좋아해", v1.spec, "4번 사진 바꿔줘", d_swap4, ctx)
    assert v2.spec["matched_count"] == 4
    assert v2.spec["asset_ids"][3] is not None
    assert v2.spec["warning"] is None
    # Slots 1..3 remain untouched
    assert v2.spec["asset_ids"][:3] == v1.spec["asset_ids"][:3]

    # $0 frame switch to Black Film
    d_frame = classify_feedback("블랙 필름으로 바꿔줘")
    v3 = handler.apply_feedback("로빈이는 먹는거를 좋아해", v2.spec, "블랙 필름으로 바꿔줘", d_frame, ctx)
    assert v3.spec["frame"] == "black_film"
    assert v3.spec["asset_ids"] == v2.spec["asset_ids"]


def test_photo_4cut_rejects_fewer_than_2_matches_with_422():
    class TooFewCurator(FallbackPhotoCurator):
        def curate(self, prompt, *, candidate_photos, candidate_metadata, max_photos=4, language="ko"):
            return PhotoCurationResult(selected_indices=[0], title="테스트", date_label="2026.12.14")

    handler = PhotoFourCutHandler(vault=_vault_with_photos(4), curator=TooFewCurator())
    ctx = VerticalContext(fonts_dir=str(FONTS_DIR), session_id="p4-err", version=1)
    with pytest.raises(NoMatchingPhotoError, match="적절한 로빈이 사진이 부족해요"):
        handler.generate_draft("우주여행 가는 로빈이", ctx)


def test_photo_4cut_end_to_end_api():
    app = create_app(use_in_memory=True, vault_query=_vault_with_photos(5))
    client = TestClient(app)

    res = client.post(
        "/api/sessions",
        json={
            "vertical": "photo_4cut",
            "prompt": "먹방 모음",
            "options": {"frame": "pink", "language": "ko"},
        },
    )
    assert res.status_code == 201
    session = res.json()
    spec = session["versions"][0]["spec"]
    assert spec["frame"] == "pink"
    assert spec["matched_count"] == 4
    assert spec["warning"] is None
