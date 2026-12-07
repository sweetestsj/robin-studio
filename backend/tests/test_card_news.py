"""Hermetic tests for Vertical 2 — 카드뉴스 (1080x1350 compositor, Vault search, toggle_stylize, swap_photo)."""
from __future__ import annotations

import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from app.feedback_router import classify_feedback
from app.main import create_app
from verticals.base import VerticalContext
from verticals.card_news import (
    CARD_SIZE,
    CardNewsHandler,
    FallbackCardCopyWriter,
    GeminiCardCopyWriter,
    SoftPastelStylizer,
    composite_card_news,
)
from verticals.vault_query import InMemoryVaultQuery, VaultCandidate

FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _solid_jpeg(color: tuple[int, int, int], size: tuple[int, int] = (1200, 900)) -> bytes:
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


class CountingCopyWriter(FallbackCardCopyWriter):
    def __init__(self) -> None:
        self.calls = 0

    def write_copy(self, prompt: str, *, tags=None):
        self.calls += 1
        return super().write_copy(prompt, tags=tags)


class CountingStylizer(SoftPastelStylizer):
    def __init__(self) -> None:
        self.calls = 0

    def stylize(self, photo_bytes: bytes) -> bytes:
        self.calls += 1
        return super().stylize(photo_bytes)


def _sample_vault() -> InMemoryVaultQuery:
    return InMemoryVaultQuery(
        [
            VaultCandidate(
                asset_id=101,
                drive_file_id="drv_watermelon",
                s3_key="vault/photos/2026/07/drv_watermelon.jpg",
                source_type="photo",
                tags=["로빈", "수박", "여름", "smile"],
                mood="행복",
                face_bbox={"x": 0.3, "y": 0.2, "w": 0.35, "h": 0.35},
                image_bytes=_solid_jpeg((240, 120, 130)),
            ),
            VaultCandidate(
                asset_id=102,
                drive_file_id="drv_vid_park",
                s3_key="vault/videos/2026/07/drv_vid_park.jpg",
                source_type="video_thumbnail",
                tags=["로빈", "공원", "비눗방울", "park"],
                mood="신남",
                face_bbox={"x": 0.4, "y": 0.25, "w": 0.3, "h": 0.3},
                image_bytes=_solid_jpeg((120, 190, 140)),
            ),
        ]
    )


def test_composite_card_news_renders_1080x1350_png():
    raw = _solid_jpeg((100, 160, 210))
    png = composite_card_news(
        raw,
        headline="할머니 댁에서 수박 먹으며 함박웃음 지은 여름날",
        subtext="#로빈 · #수박 · #여름추억",
        badge="로빈의 하루",
        date_label="2026.07.15",
        stylized=False,
        face_bbox={"x": 0.2, "y": 0.15, "w": 0.3, "h": 0.3},
        fonts_dir=FONTS_DIR,
    )
    with Image.open(io.BytesIO(png)) as img:
        assert img.format == "PNG"
        assert img.size == CARD_SIZE


def test_handler_vault_selection_zero_cost_text_edit_stylize_toggle_and_swap():
    vault = _sample_vault()
    copywriter = CountingCopyWriter()
    stylizer = CountingStylizer()
    handler = CardNewsHandler(vault=vault, copywriter=copywriter, stylizer=stylizer)
    ctx = VerticalContext(fonts_dir=str(FONTS_DIR), session_id="c1", version=1)

    # 1. Semantic Vault selection picks watermelon photo (101)
    v1 = handler.generate_draft("수박 먹으며 웃는 로빈이", ctx)
    assert v1.spec["asset_id"] == 101
    assert v1.spec["source_type"] == "photo"
    assert v1.spec["stylized"] is False
    assert copywriter.calls == 1
    assert stylizer.calls == 0

    # 2. Text edit -> $0 re-composite (no copywriter/stylizer calls)
    d_text = classify_feedback("제목 문구를 '여름 수박 최고!'로 바꿔줘")
    v2 = handler.apply_feedback(
        "수박 먹으며 웃는 로빈이", v1.spec, "제목 문구를 '여름 수박 최고!'로 바꿔줘", d_text, ctx
    )
    assert v2.spec["headline"] == "여름 수박 최고!"
    assert copywriter.calls == 1 and stylizer.calls == 0
    assert v2.media_bytes != v1.media_bytes

    # 3. Toggle stylize -> ON (calls stylizer once), then back to raw (0 extra calls)
    d_style = classify_feedback("일러스트 스타일로 토글해줘")
    v3 = handler.apply_feedback(
        "수박 먹으며 웃는 로빈이", v2.spec, "일러스트 스타일로 토글해줘", d_style, ctx
    )
    assert v3.spec["stylized"] is True
    assert stylizer.calls == 1

    d_raw = classify_feedback("원본 사진으로 바꿔줘")
    v4 = handler.apply_feedback(
        "수박 먹으며 웃는 로빈이", v3.spec, "원본 사진으로 바꿔줘", d_raw, ctx
    )
    assert v4.spec["stylized"] is False
    assert stylizer.calls == 1

    # 4. Swap photo -> picks next Vault asset (102, video_thumbnail!)
    d_swap = classify_feedback("다른 사진으로 바꿔줘")
    v5 = handler.apply_feedback(
        "수박 먹으며 웃는 로빈이", v4.spec, "다른 사진으로 바꿔줘", d_swap, ctx
    )
    assert v5.spec["asset_id"] == 102
    assert v5.spec["source_type"] == "video_thumbnail"


def test_gemini_card_copywriter_mocked_http():
    writer = GeminiCardCopyWriter(api_key="fake-key")
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "badge": "여름 기록",
                                    "headline": "수박 한 입, 웃음 한가득",
                                    "subtext": "할머니 댁 마당에서 보낸 달콤한 오후",
                                }
                            )
                        }
                    ]
                }
            }
        ]
    }
    with patch("verticals.card_news.clients.httpx.post", return_value=mock_resp):
        copy = writer.write_copy("수박 먹는 로빈이", tags=["로빈", "수박"])

    assert copy.badge == "여름 기록"
    assert copy.headline == "수박 한 입, 웃음 한가득"


def test_end_to_end_api_renders_real_card_news_png():
    app = create_app(use_in_memory=True, vault_query=_sample_vault())
    client = TestClient(app)

    res = client.post(
        "/api/sessions",
        json={"vertical": "card_news", "prompt": "공원에서 비눗방울 놀이"},
    )
    assert res.status_code == 201
    session = res.json()
    assert session["versions"][0]["spec"]["asset_id"] == 102
    assert session["versions"][0]["spec"]["source_type"] == "video_thumbnail"

    media_path = session["latest_output_url"].replace("http://testserver", "")
    png_res = client.get(media_path)
    assert png_res.status_code == 200
    with Image.open(io.BytesIO(png_res.content)) as img:
        assert img.size == (1080, 1350)


def test_card_news_shortlist_relevance_gate_raises_friendly_error():
    import pytest
    from verticals.base import NoMatchingPhotoError
    from verticals.card_news.clients import CardCopy

    class RejectingCardWriter(FallbackCardCopyWriter):
        def write_copy(self, prompt, *, tags=None, candidate_photos=None, candidate_metadata=None, language="ko"):
            assert candidate_photos is not None and len(candidate_photos) == 2
            return CardCopy(
                badge="로빈의 하루",
                headline="테스트",
                subtext="",
                date_label="2026.12.07",
                selected_photo_index=-1,
            )

    handler = CardNewsHandler(vault=_sample_vault(), copywriter=RejectingCardWriter())
    ctx_ko = VerticalContext(fonts_dir=str(FONTS_DIR), session_id="c-rej-ko", version=1)
    with pytest.raises(NoMatchingPhotoError, match="적절한 로빈이 사진이 없네요"):
        handler.generate_draft("우주여행 가는 로빈이", ctx_ko)

    ctx_en = VerticalContext(fonts_dir=str(FONTS_DIR), session_id="c-rej-en", version=1, options={"language": "en"})
    with pytest.raises(NoMatchingPhotoError, match="No matching Robin photo"):
        handler.generate_draft("Robin flying to Mars", ctx_en)


def test_card_news_hybrid_reranking_excludes_unrelated_baekil_photo():
    vault = InMemoryVaultQuery(
        [
            VaultCandidate(
                asset_id=201,
                drive_file_id="drv_baekil",
                s3_key="vault/photos/baekil.jpg",
                source_type="photo",
                tags=["로빈", "백일", "100-day", "가족"],
                mood="happy",
                image_bytes=_solid_jpeg((240, 220, 210)),
            ),
            VaultCandidate(
                asset_id=202,
                drive_file_id="drv_park",
                s3_key="vault/photos/park.jpg",
                source_type="photo",
                tags=["로빈", "공원", "야외", "산책"],
                mood="joyful",
                image_bytes=_solid_jpeg((140, 210, 150)),
            ),
        ]
    )
    handler = CardNewsHandler(vault=vault)
    ctx = VerticalContext(fonts_dir=str(FONTS_DIR), session_id="c-park", version=1)
    out = handler.generate_draft("공원에서 즐겁게 산책하는 로빈이", ctx)
    assert out.spec["asset_id"] == 202


def test_card_news_wrap_lines_balances_words_and_avoids_midword_splits():
    from PIL import ImageDraw, ImageFont
    from app.fonts import font_path
    from verticals.card_news.compositor import _wrap_lines

    canvas = Image.new("RGB", (1080, 1350))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(str(font_path("jua", FONTS_DIR)), 68)
    max_w = 1080 - 128

    # Natural punctuation break: never slices "응원" into "응" / "원"
    lines = _wrap_lines(draw, "엄마 힘내라! 로빈이의 사랑스러운 응원", font, max_w, max_lines=2)
    assert lines == ["엄마 힘내라!", "로빈이의 사랑스러운 응원"]

    # Balanced split without punctuation: keeps all Korean words intact
    lines2 = _wrap_lines(draw, "수박 한 입 먹고 함박웃음 짓는 우리 로빈이", font, max_w, max_lines=2)
    assert len(lines2) == 2
    assert " ".join(lines2) == "수박 한 입 먹고 함박웃음 짓는 우리 로빈이"
    assert len(lines2[1]) > 2


