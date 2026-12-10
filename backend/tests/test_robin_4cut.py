"""Hermetic tests for Vertical 1 — 로빈네컷 (character sheet, compositor, handler, API)."""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from app.feedback_router import classify_feedback
from app.main import create_app
from verticals.base import VerticalContext
from verticals.robin_4cut import (
    ROBIN_CHARACTER_SHEET,
    FallbackPastelGenerator,
    GeminiFourCutGenerator,
    RobinFourCutHandler,
    build_2x2_grid_prompt,
    build_single_panel_prompt,
    composite_robin_4cut,
    split_2x2_grid,
)

FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


class CountingGenerator(FallbackPastelGenerator):
    """Spy wrapper around FallbackPastelGenerator to verify $0 re-compositing."""

    def __init__(self) -> None:
        self.plan_calls = 0
        self.grid_calls = 0
        self.panel_calls = 0

    def plan_script(self, prompt: str, *, real_photos=None, real_slots=None):
        self.plan_calls += 1
        return super().plan_script(prompt, real_photos=real_photos, real_slots=real_slots)

    def generate_grid_2x2(
        self,
        panel_prompts,
        *,
        prop_descriptions=None,
        prop_refs=None,
        style_id="pastel",
        character_continuity=None,
    ):
        self.grid_calls += 1
        return super().generate_grid_2x2(
            panel_prompts,
            prop_descriptions=prop_descriptions,
            prop_refs=prop_refs,
            style_id=style_id,
            character_continuity=character_continuity,
        )

    def generate_single_panel(
        self,
        panel_prompt,
        *,
        prop_descriptions=None,
        prop_refs=None,
        style_id="pastel",
        character_continuity=None,
    ):
        self.panel_calls += 1
        return super().generate_single_panel(
            panel_prompt,
            prop_descriptions=prop_descriptions,
            prop_refs=prop_refs,
            style_id=style_id,
            character_continuity=character_continuity,
        )


def test_prompts_include_locked_character_sheet_and_no_text_guardrail():
    grid_prompt = build_2x2_grid_prompt(
        ["scene 1", "scene 2", "scene 3", "scene 4"],
        prop_descriptions=["yellow watering can"],
    )
    assert ROBIN_CHARACTER_SHEET in grid_prompt
    assert "ABSOLUTELY NO TEXT" in grid_prompt
    assert "NO KOREAN HANGUL" in grid_prompt
    assert "yellow watering can" in grid_prompt

    single_prompt = build_single_panel_prompt("Robin eating strawberries")
    assert ROBIN_CHARACTER_SHEET in single_prompt
    assert "NO KOREAN HANGUL" in single_prompt


def test_split_and_composite_2x2_and_1x4_layouts():
    gen = FallbackPastelGenerator()
    script = gen.plan_script("공원에서 비눗방울 놀이")
    grid_bytes = gen.generate_grid_2x2(script.panel_prompts)
    panels = split_2x2_grid(grid_bytes)
    assert len(panels) == 4
    assert all(p.size == (480, 480) for p in panels)

    png_2x2 = composite_robin_4cut(
        panels,
        [
            "아주 길고 귀여운 로빈이의 한글 자막 테스트가 줄바꿈되는지 확인해요",
            "두 번째 컷!",
            "세 번째 컷!",
            "네 번째 컷!",
        ],
        layout="2x2",
        date_label="2026.12.02",
        fonts_dir=FONTS_DIR,
    )
    with Image.open(io.BytesIO(png_2x2)) as img:
        assert img.format == "PNG"
        assert img.size == (1080, 1350)

    png_1x4 = composite_robin_4cut(
        panels,
        script.captions,
        layout="1x4",
        date_label="2026.12.02",
        fonts_dir=FONTS_DIR,
    )
    with Image.open(io.BytesIO(png_1x4)) as img:
        assert img.format == "PNG"
        assert img.size == (640, 1920)


def test_handler_zero_cost_text_edit_layout_toggle_and_single_panel_regen():
    gen = CountingGenerator()
    handler = RobinFourCutHandler(generator=gen)
    ctx = VerticalContext(fonts_dir=str(FONTS_DIR), session_id="s1", version=1)

    # 1. Draft generation
    v1 = handler.generate_draft("딸기 먹으며 웃는 로빈이", ctx)
    assert v1.media_bytes is not None
    assert gen.plan_calls == 1
    assert gen.grid_calls == 1
    assert gen.panel_calls == 0

    # 2. Text edit -> $0 re-composite (NO model calls!)
    d_text = classify_feedback("2번 컷 문구를 '딸기 냠냠!'으로 바꿔줘")
    v2 = handler.apply_feedback(
        "딸기 먹으며 웃는 로빈이", v1.spec, "2번 컷 문구를 '딸기 냠냠!'으로 바꿔줘", d_text, ctx
    )
    assert v2.spec["captions"][1] == "딸기 냠냠!"
    assert gen.plan_calls == 1 and gen.grid_calls == 1 and gen.panel_calls == 0
    assert v2.media_bytes != v1.media_bytes

    # 3. Layout toggle 2x2 -> 1x4 -> $0 re-composite (NO model calls!)
    d_layout = classify_feedback("1×4 세로로 바꿔줘")
    v3 = handler.apply_feedback("딸기 먹으며 웃는 로빈이", v2.spec, "1×4 세로로 바꿔줘", d_layout, ctx)
    assert v3.spec["layout"] == "1x4"
    assert gen.plan_calls == 1 and gen.grid_calls == 1 and gen.panel_calls == 0
    with Image.open(io.BytesIO(v3.media_bytes or b"")) as img:
        assert img.size == (640, 1920)

    # 4. Targeted panel 3 redraw -> calls generate_single_panel once, keeps panels 1,2,4 intact
    d_panel = classify_feedback("3번 컷 다시 그려줘")
    v4 = handler.apply_feedback("딸기 먹으며 웃는 로빈이", v3.spec, "3번 컷 다시 그려줘", d_panel, ctx)
    assert gen.panel_calls == 1
    assert gen.grid_calls == 1
    assert v4.spec["panels_b64"][0] == v3.spec["panels_b64"][0]
    assert v4.spec["panels_b64"][1] == v3.spec["panels_b64"][1]
    assert v4.spec["panels_b64"][3] == v3.spec["panels_b64"][3]


def test_gemini_fourcut_generator_mocked_http():
    gen = GeminiFourCutGenerator(api_key="fake-key")
    sample_png = FallbackPastelGenerator().generate_grid_2x2(["a", "b", "c", "d"])

    script_resp = MagicMock()
    script_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "captions": ["하나", "둘", "셋", "넷"],
                                    "panel_prompts": ["p1", "p2", "p3", "p4"],
                                }
                            )
                        }
                    ]
                }
            }
        ]
    }
    img_resp = MagicMock()
    img_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": "image/png",
                                "data": base64.b64encode(sample_png).decode("ascii"),
                            }
                        }
                    ]
                }
            }
        ]
    }

    with patch("verticals.robin_4cut.clients.httpx.post", side_effect=[script_resp, img_resp]):
        script = gen.plan_script("소풍")
        grid = gen.generate_grid_2x2(script.panel_prompts)

    assert script.captions == ["하나", "둘", "셋", "넷"]
    assert grid.startswith(b"\x89PNG")


def test_end_to_end_api_renders_real_robin_4cut_png():
    app = create_app(use_in_memory=True)
    client = TestClient(app)

    res = client.post(
        "/api/sessions",
        json={"vertical": "robin_4cut", "prompt": "놀이터에서 미끄럼틀 탄 날"},
    )
    assert res.status_code == 201
    session = res.json()
    sid = session["id"]
    url_v1 = session["latest_output_url"].replace("http://testserver", "")
    png_v1 = client.get(url_v1)
    assert png_v1.status_code == 200
    with Image.open(io.BytesIO(png_v1.content)) as img:
        assert img.size == (1080, 1350)

    res2 = client.post(
        f"/api/sessions/{sid}/feedback",
        json={"feedback": "1×4 세로로 바꿔줘"},
    )
    assert res2.status_code == 200
    url_v2 = res2.json()["latest_output_url"].replace("http://testserver", "")
    png_v2 = client.get(url_v2)
    assert png_v2.status_code == 200
    with Image.open(io.BytesIO(png_v2.content)) as img:
        assert img.size == (640, 1920)


def test_handler_mixes_1_to_3_real_robin_photos_and_swaps_at_zero_cost():
    from verticals.vault_query import InMemoryVaultQuery, VaultCandidate, make_fallback_photo_bytes

    captured_refs: list[bytes] = []

    class RefSpyGenerator(CountingGenerator):
        def __init__(self) -> None:
            super().__init__()
            self.plan_real_photos_count = 0

        def plan_script(self, prompt: str, *, real_photos=None, real_slots=None):
            if real_photos:
                self.plan_real_photos_count = len(real_photos)
            return super().plan_script(prompt, real_photos=real_photos, real_slots=real_slots)

        def generate_grid_2x2(
            self,
            panel_prompts,
            *,
            prop_descriptions=None,
            prop_refs=None,
            style_id="pastel",
            character_continuity=None,
        ):
            if prop_refs:
                captured_refs.extend(prop_refs)
            return super().generate_grid_2x2(
                panel_prompts,
                prop_descriptions=prop_descriptions,
                prop_refs=prop_refs,
                style_id=style_id,
                character_continuity=character_continuity,
            )

    vault = InMemoryVaultQuery(
        [
            VaultCandidate(
                asset_id=i,
                drive_file_id=f"gp_{i}",
                s3_key=f"vault/photos/2026/05/gp_{i}.jpg",
                source_type="photo",
                tags=["로빈", "딸기", "웃음"],
                face_bbox={"x": 0.3, "y": 0.2, "w": 0.4, "h": 0.4},
                image_bytes=make_fallback_photo_bytes(
                    size=(1200, 900), accent=((i * 50) % 255, 160, 200)
                ),
            )
            for i in range(1, 5)
        ]
    )
    gen = RefSpyGenerator()
    handler = RobinFourCutHandler(generator=gen, vault=vault, default_real_photos=2)
    ctx = VerticalContext(fonts_dir=str(FONTS_DIR), session_id="s_ref", version=1)

    # Default mixes 2 real Robin photos (slots 1 & 3) + 2 cartoon panels (slots 0 & 2)
    out = handler.generate_draft("딸기 먹으며 웃는 로빈이", ctx)
    assert out.spec["real_photo_slots"] == [1, 3]
    assert len(out.spec["real_asset_ids"]) == 2
    assert 1 <= len(out.spec["real_asset_ids"]) <= 3
    assert len(captured_refs) == 2

    # swap_photo replaces the real photo slots at $0 (no extra image-gen calls)
    d_swap = classify_feedback("다른 사진으로 바꿔줘")
    out2 = handler.apply_feedback("딸기 먹으며 웃는 로빈이", out.spec, "다른 사진으로 바꿔줘", d_swap, ctx)
    assert gen.grid_calls == 1 and gen.panel_calls == 0
    assert set(out2.spec["real_asset_ids"]).isdisjoint(set(out.spec["real_asset_ids"]))

    # Explicit "사진 3장" mixes 3 real photos + 1 cartoon panel (max 3)
    out3 = handler.generate_draft("딸기 먹으며 웃는 로빈이 사진 3장", ctx)
    assert out3.spec["real_photo_slots"] == [0, 1, 3]
    assert len(out3.spec["real_asset_ids"]) == 3


def test_drawing_style_presets_and_korean_style_switch():
    from verticals.robin_4cut.character_sheet import STYLE_PRESETS, detect_style_from_text

    assert set(STYLE_PRESETS.keys()) == {
        "pastel",
        "instatoon",
        "ghibli",
        "crayon",
        "clay3d",
        "slamdunk",
        "hajime",
    }
    assert detect_style_from_text("슬램덩크 스타일로 그려줘") == "slamdunk"
    assert detect_style_from_text("더파이팅풍으로 바꿔줘") == "hajime"

    app = create_app(use_in_memory=True)
    client = TestClient(app)
    res = client.post(
        "/api/sessions",
        json={
            "vertical": "robin_4cut",
            "prompt": "딸기 먹는 로빈이",
            "options": {"style": "slamdunk"},
        },
    )
    assert res.status_code == 201
    session = res.json()
    assert session["versions"][0]["spec"]["style"] == "slamdunk"
    assert session["versions"][0]["spec"]["style_label"] == "슬램덩크"

    res2 = client.post(
        f"/api/sessions/{session['id']}/feedback",
        json={"feedback": "더파이팅풍 스타일로 바꿔줘"},
    )
    assert res2.status_code == 200
    assert res2.json()["versions"][-1]["spec"]["style"] == "hajime"
    assert res2.json()["versions"][-1]["spec"]["style_label"] == "더파이팅"
    hajime_prompt = build_2x2_grid_prompt(["a", "b", "c", "d"], style_id="hajime")
    assert "NO JAPANESE KATAKANA" in hajime_prompt
    assert "Japanese boxing" not in hajime_prompt


def test_select_diverse_candidates_skips_same_event_burst():
    from datetime import datetime, timedelta, timezone
    from verticals.vault_query import VaultCandidate, select_diverse_candidates

    t0 = datetime(2025, 4, 1, 12, 0, tzinfo=timezone.utc)
    cands = [
        VaultCandidate(1, "d1", "k1", "photo", taken_at=t0),
        VaultCandidate(2, "d2", "k2", "photo", taken_at=t0 + timedelta(minutes=5)),
        VaultCandidate(3, "d3", "k3", "photo", taken_at=t0 + timedelta(days=10)),
    ]
    picked = select_diverse_candidates(cands, 2, min_hours_apart=2.0)
    assert [c.asset_id for c in picked] == [1, 3]


def test_korean_negation_excludes_baekil_photos():
    from verticals.vault_query import InMemoryVaultQuery, VaultCandidate, parse_query_negations

    pos, negs = parse_query_negations("로빈이가 연예인 되는 만화. 백일사진 쓰지말것")
    assert "백일" not in pos
    assert "백일" in negs and "100-day" in negs

    vault = InMemoryVaultQuery(
        [
            VaultCandidate(1, "d1", "k1", "photo", tags=["로빈", "백일", "100-day", "연예인"]),
            VaultCandidate(2, "d2", "k2", "photo", tags=["로빈", "웃음", "공원"]),
        ]
    )
    results = vault.search("로빈이가 연예인 되는 만화. 백일사진 쓰지말것", limit=2)
    assert [r.asset_id for r in results] == [2]


def test_hybrid_facet_reranking_penalizes_unrelated_baekil_photo():
    from verticals.vault_query import VaultCandidate, extract_query_facets, rerank_candidates_hybrid

    facets = extract_query_facets("놀이터에서 즐거운 로빈이")
    assert "놀이터" in facets.locations and "playground" in facets.locations
    assert "happy" in facets.emotions
    assert facets.events == []

    # Even if vector search ranks the 백일 photo first, hybrid scoring promotes the playground photo and demotes 백일
    cands = [
        VaultCandidate(1, "d1", "k1", "photo", tags=["로빈", "백일", "100-day", "가족"], mood="happy"),
        VaultCandidate(2, "d2", "k2", "photo", tags=["로빈", "놀이터", "미끄럼틀", "야외"], mood="joyful"),
        VaultCandidate(3, "d3", "k3", "photo", tags=["로빈", "웃음", "실내"], mood="smiling"),
    ]
    ranked = rerank_candidates_hybrid(cands, "놀이터에서 즐거운 로빈이", top_k=3, jitter=0.0)
    assert [c.asset_id for c in ranked] == [2, 3, 1]


def test_shortlist_relevance_gate_raises_friendly_error_when_no_photo_matches():
    import pytest
    from verticals.base import NoMatchingPhotoError
    from verticals.robin_4cut.clients import FourCutScript
    from verticals.vault_query import InMemoryVaultQuery, VaultCandidate

    class RejectingWriter(FallbackPastelGenerator):
        def __init__(self) -> None:
            self.seen_meta = None
            self.grid_calls = 0

        def plan_script(self, prompt, *, real_photos=None, real_slots=None, candidate_metadata=None, max_real_photos=None, language="ko"):
            self.seen_meta = candidate_metadata
            base = super().plan_script(prompt, language=language)
            return FourCutScript(
                date_label=base.date_label,
                captions=base.captions,
                panel_prompts=base.panel_prompts,
                character_continuity="baby Robin in blue bucket hat",
                selected_photo_indices=[],
                selected_slots=[],
            )

        def generate_grid_2x2(self, panel_prompts, *, prop_descriptions=None, prop_refs=None, style_id="pastel", character_continuity=None):
            self.grid_calls += 1
            return super().generate_grid_2x2(
                panel_prompts,
                prop_descriptions=prop_descriptions,
                prop_refs=prop_refs,
                style_id=style_id,
                character_continuity=character_continuity,
            )

    vault = InMemoryVaultQuery(
        [
            VaultCandidate(10, "d10", "k10", "photo", tags=["로빈", "백일", "100-day"], mood="happy"),
            VaultCandidate(11, "d11", "k11", "photo", tags=["로빈", "실내", "침대"], mood="cozy"),
        ]
    )
    gen = RejectingWriter()
    handler = RobinFourCutHandler(generator=gen, vault=vault, default_real_photos=1)
    ctx_ko = VerticalContext(fonts_dir=FONTS_DIR, session_id="s1", version=1)
    with pytest.raises(NoMatchingPhotoError, match="적절한 로빈이 사진이 없어요"):
        handler.generate_draft("로빈이가 권투 챔피언 되는 만화", ctx_ko)

    ctx_en = VerticalContext(fonts_dir=FONTS_DIR, session_id="s2", version=1, options={"language": "en"})
    with pytest.raises(NoMatchingPhotoError, match="No matching Robin photo"):
        handler.generate_draft("Robin becomes a boxing champion", ctx_en)

    assert gen.seen_meta is not None and len(gen.seen_meta) == 2
    assert gen.grid_calls == 0


def test_shortlist_writer_picks_matching_candidate_and_custom_slot():
    from verticals.robin_4cut.clients import FourCutScript
    from verticals.vault_query import InMemoryVaultQuery, VaultCandidate

    class PickingWriter(FallbackPastelGenerator):
        def plan_script(self, prompt, *, real_photos=None, real_slots=None, candidate_metadata=None, max_real_photos=None):
            base = super().plan_script(prompt)
            # Pick the 2nd candidate (index 1) and place it in Panel 2 (slot 1)
            return FourCutScript(
                date_label=base.date_label,
                captions=base.captions,
                panel_prompts=base.panel_prompts,
                selected_photo_indices=[1],
                selected_slots=[1],
            )

    vault = InMemoryVaultQuery(
        [
            VaultCandidate(20, "d20", "k20", "photo", tags=["로빈", "놀이터", "미끄럼틀"], mood="happy"),
            VaultCandidate(21, "d21", "k21", "photo", tags=["로빈", "공원", "웃음"], mood="joyful"),
        ]
    )
    handler = RobinFourCutHandler(generator=PickingWriter(), vault=vault, default_real_photos=1)
    ctx = VerticalContext(fonts_dir=FONTS_DIR, session_id="s2", version=1)
    out = handler.generate_draft("놀이터에서 즐거운 로빈이", ctx)

    assert out.spec["real_photo_slots"] == [1]
    assert len(out.spec["real_asset_ids"]) == 1
    assert out.spec["real_asset_ids"][0] in {20, 21}


def test_english_language_option_sets_english_header_and_captions():
    handler = RobinFourCutHandler()
    ctx = VerticalContext(fonts_dir=FONTS_DIR, session_id="s-en", version=1, options={"language": "en"})
    out = handler.generate_draft("Robin at the playground", ctx)
    assert out.spec["header_text"] == "ROBIN 4-CUT"
    assert out.spec["language"] == "en"
    assert any("begins!" in c or "Happy Robin" in c for c in out.spec["captions"])


def test_keep_photo_redo_comic_preserves_real_photo_and_rewrites_story():
    from verticals.vault_query import InMemoryVaultQuery, VaultCandidate

    vault = InMemoryVaultQuery(
        [
            VaultCandidate(
                31, "d31", "k31", "photo",
                tags=["로빈", "딸기", "먹방"], mood="happy",
                face_bbox={"x": 0.3, "y": 0.2, "w": 0.3, "h": 0.3},
            ),
            VaultCandidate(
                32, "d32", "k32", "photo",
                tags=["로빈", "웃음", "집"], mood="smiling",
                face_bbox={"x": 0.35, "y": 0.25, "w": 0.3, "h": 0.3},
            ),
        ]
    )
    handler = RobinFourCutHandler(vault=vault, default_real_photos=1)
    ctx = VerticalContext(fonts_dir=FONTS_DIR, session_id="s-keep", version=1)
    v1 = handler.generate_draft("로빈이는 먹는거를 좋아해", ctx)
    assert len(v1.spec["real_photo_slots"]) == 1
    slot = v1.spec["real_photo_slots"][0]
    orig_photo_b64 = v1.spec["panels_b64"][slot]
    orig_asset_ids = list(v1.spec["real_asset_ids"])

    decision = classify_feedback("사진은 그대로, 만화만 다시")
    v2 = handler.apply_feedback(
        "로빈이는 먹는거를 좋아해",
        v1.spec,
        "사진은 그대로, 만화만 다시",
        decision,
        ctx,
    )
    assert v2.spec["real_asset_ids"] == orig_asset_ids
    assert v2.spec["panels_b64"][slot] == orig_photo_b64
    assert v2.spec["regen_count"] == 1


def test_vision_embedder_includes_scene_caption_in_embedding():
    from worker.clients import GeminiVisionEmbedder
    from worker.models import VisionResult

    embedder = GeminiVisionEmbedder(api_key="fake-key")
    captured_payloads: list[dict] = []

    def _fake_post(url, headers=None, json=None, timeout=None):
        captured_payloads.append(json)
        m = MagicMock()
        m.status_code = 200
        if "embedContent" in url:
            m.json.return_value = {"embedding": {"values": [0.1] * 768}}
        else:
            m.json.return_value = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"caption": "Baby Robin eating strawberries in a highchair", "tags": ["로빈", "딸기"], "mood": "행복", "age_label": "10개월", "face_bbox": null, "eyes_open_score": 0.95}'
                                }
                            ]
                        }
                    }
                ]
            }
        return m

    with patch("worker.clients.httpx.post", side_effect=_fake_post):
        vision = embedder.analyze_image(b"\xff\xd8\xff\xd9")
        assert isinstance(vision, VisionResult)
        assert vision.caption == "Baby Robin eating strawberries in a highchair"
        vec = embedder.embed_asset(vision)
        assert len(vec) == 768
        embed_text = captured_payloads[-1]["content"]["parts"][0]["text"]
        assert "Baby Robin eating strawberries in a highchair" in embed_text


def test_face_aware_panel_preserves_top_headroom_when_face_near_top():
    from verticals.robin_4cut.handler import _face_aware_panel

    # Tall portrait image (600x1000) with a bright red "face" near the very top (y=0.04..0.22)
    img = Image.new("RGB", (600, 1000), (220, 220, 220))
    for y in range(40, 220):
        for x in range(220, 380):
            img.putpixel((x, y), (240, 30, 30))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    panel = _face_aware_panel(
        buf.getvalue(),
        face_bbox={"x": 0.36, "y": 0.04, "w": 0.26, "h": 0.18},
        size=(540, 540),
    )
    # Count red pixels near the top half of the cropped panel — face must be preserved, not clipped!
    red_pixels = sum(
        1
        for y in range(0, 300)
        for x in range(100, 440)
        if panel.getpixel((x, y))[0] > 200 and panel.getpixel((x, y))[1] < 80
    )
    assert red_pixels > 5000


def test_compositor_renders_optional_speech_bubbles_on_selected_panels():
    panels = [Image.new("RGB", (480, 480), (240, 220, 210)) for _ in range(4)]
    no_bubbles = composite_robin_4cut(
        panels, ["한 컷", "두 컷", "세 컷", "네 컷"], fonts_dir=FONTS_DIR
    )
    with_bubbles = composite_robin_4cut(
        panels,
        ["한 컷", "두 컷", "세 컷", "네 컷"],
        bubbles=["냠냠!", "", "에잇!", "성공!"],
        bubble_sides=["right", "left", "right", "left"],
        fonts_dir=FONTS_DIR,
    )
    assert with_bubbles != no_bubbles
    with Image.open(io.BytesIO(with_bubbles)) as out_img:
        assert out_img.size == (1080, 1350)


def test_auto_1_to_2_real_photos_budget_passed_to_writer():
    from verticals.robin_4cut.clients import FourCutScript
    from verticals.vault_query import InMemoryVaultQuery, VaultCandidate

    seen_max: list[int | None] = []

    class AutoSpyWriter(FallbackPastelGenerator):
        def plan_script(self, prompt, *, real_photos=None, real_slots=None, candidate_metadata=None, max_real_photos=None, language="ko"):
            seen_max.append(max_real_photos)
            base = super().plan_script(prompt, language=language)
            return FourCutScript(
                date_label=base.date_label,
                captions=base.captions,
                panel_prompts=base.panel_prompts,
                selected_photo_indices=[0, 1] if (max_real_photos or 1) >= 2 else [0],
                selected_slots=[1, 3] if (max_real_photos or 1) >= 2 else [3],
                bubbles=["", "냠냠!", "", "최고!"],
            )

    vault = InMemoryVaultQuery(
        [
            VaultCandidate(41, "d41", "k41", "photo", tags=["로빈", "딸기", "먹방"], mood="happy"),
            VaultCandidate(42, "d42", "k42", "photo", tags=["로빈", "간식", "웃음"], mood="joyful"),
        ]
    )
    handler = RobinFourCutHandler(generator=AutoSpyWriter(), vault=vault, default_real_photos=1)
    ctx = VerticalContext(fonts_dir=FONTS_DIR, session_id="s-auto", version=1)

    out_auto = handler.generate_draft("로빈이는 먹는거를 좋아해", ctx)
    assert seen_max[-1] == 2
    assert len(out_auto.spec["real_asset_ids"]) == 2
    assert out_auto.spec["bubbles"] == ["", "냠냠!", "", "최고!"]

    out_one = handler.generate_draft("로빈이는 먹는거를 좋아해 사진 1장", ctx)
    assert seen_max[-1] == 1
    assert len(out_one.spec["real_asset_ids"]) == 1



