"""Hermetic unit tests for recency-weighted hybrid scoring & dual-pool SQL retrieval."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from verticals.vault_query import (
    PostgresS3VaultQuery,
    VaultCandidate,
    extract_query_facets,
    get_recency_half_life_days,
    get_recency_weight,
    get_recent_window_days,
    rerank_candidates_hybrid,
    score_candidate_hybrid,
)


def _cand(
    asset_id: int,
    *,
    taken_at: datetime,
    tags: list[str] | None = None,
    mood: str = "happy",
    caption: str = "",
    vector_similarity: float | None = None,
) -> VaultCandidate:
    return VaultCandidate(
        asset_id=asset_id,
        drive_file_id=f"drv-{asset_id}",
        s3_key=f"vault/{asset_id}.jpg",
        source_type="photo",
        taken_at=taken_at,
        tags=tags or [],
        mood=mood,
        caption=caption,
        vector_similarity=vector_similarity,
    )


def test_recent_photo_beats_equally_relevant_older_photo():
    now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    old_eating = _cand(
        1,
        taken_at=now - timedelta(days=300),
        tags=["eating", "snack"],
        caption="Baby Robin eating a snack in highchair",
        vector_similarity=0.80,
    )
    recent_eating = _cand(
        2,
        taken_at=now - timedelta(days=5),
        tags=["eating", "snack"],
        caption="Toddler Robin eating strawberries at table",
        vector_similarity=0.76,
    )

    ranked = rerank_candidates_hybrid(
        [old_eating, recent_eating],
        "로빈이는 먹는거를 좋아해",
        top_k=2,
        jitter=0.0,
    )
    assert [c.asset_id for c in ranked] == [2, 1]


def test_strongly_relevant_older_photo_beats_off_topic_recent_photo():
    now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    old_beach = _cand(
        10,
        taken_at=now - timedelta(days=240),
        tags=["beach", "ocean", "sand", "happy"],
        caption="Robin playing in the sand at the beach",
        vector_similarity=0.84,
    )
    recent_off_topic = _cand(
        11,
        taken_at=now - timedelta(days=2),
        tags=["indoor", "sofa"],
        caption="Robin sitting quietly on the living room sofa",
        vector_similarity=0.35,
    )

    ranked = rerank_candidates_hybrid(
        [old_beach, recent_off_topic],
        "바다에서 신나게 노는 로빈이",
        top_k=2,
        jitter=0.0,
    )
    assert ranked[0].asset_id == 10


def test_throwback_prompt_disables_recency_bonus():
    for prompt in ["신생아 때 로빈이", "백일 때 사진", "어릴 때 추억", "newborn throwback"]:
        facets = extract_query_facets(prompt)
        assert facets.is_throwback is True, f"Expected throwback for {prompt!r}"

    now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    old_newborn = _cand(
        20,
        taken_at=now - timedelta(days=360),
        tags=["newborn", "sleeping"],
        caption="Newborn Robin sleeping in swaddle",
        vector_similarity=0.85,
    )
    recent_sleeping = _cand(
        21,
        taken_at=now - timedelta(days=3),
        tags=["sleeping"],
        caption="Toddler Robin taking an afternoon nap",
        vector_similarity=0.80,
    )

    facets = extract_query_facets("신생아 때 잠자는 로빈이")
    old_score = score_candidate_hybrid(old_newborn, facets, anchor_dt=now)
    recent_score = score_candidate_hybrid(recent_sleeping, facets, anchor_dt=now)
    assert old_score > recent_score


def test_dynamic_anchor_shifts_forward_with_incremental_uploads():
    dec_2026 = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    jun_2027 = datetime(2027, 6, 20, 12, 0, tzinfo=timezone.utc)

    c_2026 = _cand(30, taken_at=dec_2026, tags=["park"], vector_similarity=0.75)
    c_2027 = _cand(31, taken_at=jun_2027, tags=["park"], vector_similarity=0.75)

    # Before 2027 upload, 2026 is the anchor -> gets full +0.80 bonus
    facets = extract_query_facets("공원 산책")
    score_as_newest = score_candidate_hybrid(c_2026, facets, anchor_dt=dec_2026)

    # After incremental 2027 upload, anchor automatically shifts to 2027
    ranked = rerank_candidates_hybrid([c_2026, c_2027], "공원 산책", top_k=2, jitter=0.0)
    assert [c.asset_id for c in ranked] == [31, 30]

    score_2026_after = score_candidate_hybrid(c_2026, facets, anchor_dt=jun_2027)
    score_2027_after = score_candidate_hybrid(c_2027, facets, anchor_dt=jun_2027)
    assert score_2027_after == score_as_newest
    assert score_2026_after < score_2027_after


def test_postgres_dual_pool_merges_and_deduplicates_and_skips_pool_b_on_throwback():
    now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    old_row = (101, "d1", "k1", "photo", ["park"], "happy", "6m", None, now - timedelta(days=300), "old park", 0.82)
    shared_row = (102, "d2", "k2", "photo", ["park"], "happy", "14m", None, now - timedelta(days=20), "recent park", 0.79)
    recent_only_row = (103, "d3", "k3", "photo", ["park"], "happy", "15m", None, now - timedelta(days=5), "newest park", 0.74)

    mock_cur = MagicMock()
    mock_cur.__enter__.return_value = mock_cur
    # First search (normal prompt): Pool A returns [old_row, shared_row], Pool B returns [shared_row, recent_only_row]
    mock_cur.fetchall.side_effect = [
        [old_row, shared_row],
        [shared_row, recent_only_row],
    ]
    mock_conn = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value = mock_cur

    with patch("verticals.vault_query.psycopg.connect", return_value=mock_conn), patch(
        "verticals.vault_query.boto3.client", return_value=MagicMock()
    ):
        vq = PostgresS3VaultQuery(
            database_url="postgresql://test",
            s3_endpoint_url="http://localhost:9000",
            s3_access_key="k",
            s3_secret_key="s",
            s3_bucket="b",
            embed_fn=lambda _q: [0.1] * 4,
        )
        results = vq.search("공원에서 노는 로빈이", limit=60)
        assert [c.asset_id for c in results] == [101, 102, 103]
        assert results[0].vector_similarity == 0.82
        assert results[2].vector_similarity == 0.74

        # Second search (throwback prompt): skips Pool B, only 1 SELECT executed
        mock_cur.execute.reset_mock()
        mock_cur.fetchall.side_effect = [[old_row]]
        tb_results = vq.search("신생아 때 로빈이", limit=60)
        assert [c.asset_id for c in tb_results] == [101]
        select_calls = [
            call for call in mock_cur.execute.call_args_list if "SELECT" in str(call.args[0])
        ]
        assert len(select_calls) == 1


def test_recency_env_overrides(monkeypatch):
    monkeypatch.setenv("ROBIN_RECENCY_WEIGHT", "0.45")
    monkeypatch.setenv("ROBIN_RECENCY_HALF_LIFE_DAYS", "150")
    monkeypatch.setenv("ROBIN_RECENT_WINDOW_DAYS", "90")
    assert get_recency_weight() == 0.45
    assert get_recency_half_life_days() == 150.0
    assert get_recent_window_days() == 90

    monkeypatch.setenv("ROBIN_RECENCY_WEIGHT", "invalid")
    assert get_recency_weight() == 0.80
