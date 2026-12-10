"""Hermetic tests for Vault caption backfill and caption-aware hybrid reranking."""
from __future__ import annotations

from verticals.vault_query import VaultCandidate, rerank_candidates_hybrid
from worker.backfill_captions import backfill_assets
from worker.models import VisionResult


def test_backfill_assets_updates_rows_and_continues_on_single_failure():
    class StubVision:
        def analyze_image(self, image_bytes: bytes, mime_type: str = "image/jpeg") -> VisionResult:
            if image_bytes == b"bad":
                raise RuntimeError("corrupt jpeg")
            return VisionResult(
                tags=["로빈", "딸기", "eating"],
                mood="행복",
                age_label="10개월",
                face_bbox={"x": 0.3, "y": 0.2, "w": 0.3, "h": 0.3},
                eyes_open_score=0.95,
                caption="Baby Robin laughing while eating strawberries in a highchair",
            )

        def embed_asset(self, vision: VisionResult, filename: str = "") -> list[float]:
            return [0.25] * 768

    updated_rows: list[tuple] = []

    def _load(key: str) -> bytes:
        return b"bad" if "bad" in key else b"good-jpeg"

    def _update(asset_id, caption, tags, mood, age_label, face_bbox, vec):
        updated_rows.append((asset_id, caption, tags, mood, len(vec)))

    report = backfill_assets(
        [(1, "vault/photos/ok1.jpg"), (2, "vault/photos/bad.jpg"), (3, "vault/photos/ok2.jpg")],
        load_bytes=_load,
        vision=StubVision(),
        update_row=_update,
    )
    assert report.total_candidates == 3
    assert report.updated == 2
    assert report.failed == 1
    assert [r[0] for r in updated_rows] == [1, 3]
    assert "strawberries" in updated_rows[0][1]
    assert updated_rows[0][4] == 768


def test_hybrid_reranking_matches_rich_scene_caption_even_with_sparse_tags():
    cands = [
        VaultCandidate(
            1, "d1", "k1", "photo",
            tags=["로빈", "실내"],
            mood="행복",
            caption="Baby Robin sitting at a 100-day baekil celebration table with family",
        ),
        VaultCandidate(
            2, "d2", "k2", "photo",
            tags=["로빈", "집"],
            mood="행복",
            caption="Baby Robin grinning while eating red strawberries in a highchair",
        ),
    ]
    ranked = rerank_candidates_hybrid(cands, "로빈이는 먹는거를 좋아해", top_k=2, jitter=0.0)
    assert ranked[0].asset_id == 2
