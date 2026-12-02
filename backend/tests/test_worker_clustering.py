"""Hermetic unit tests for burst near-duplicate clustering and winner selection."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from worker.clustering import cluster_bursts, cosine_similarity, select_winner
from worker.models import DriveFile, PhotoCandidate, VisionResult


def _cand(
    file_id: str,
    offset_seconds: int,
    *,
    phash: str = "0000000000000000",
    sharpness: float = 100.0,
    eyes_open: float = 1.0,
    embedding: list[float] | None = None,
) -> PhotoCandidate:
    base = datetime(2026, 6, 1, 10, 0, 0, tzinfo=timezone.utc)
    ts = base + timedelta(seconds=offset_seconds)
    return PhotoCandidate(
        drive_file=DriveFile(
            id=file_id,
            name=f"{file_id}.jpg",
            mime_type="image/jpeg",
            created_time=ts,
        ),
        raw_bytes=b"fake",
        taken_at=ts,
        phash=phash,
        sharpness=sharpness,
        width=1600,
        height=1200,
        vision=VisionResult(tags=["로빈", "robin"], eyes_open_score=eyes_open),
        embedding=embedding,
    )


def test_cluster_bursts_groups_within_90s_and_splits_beyond_90s():
    c1 = _cand("f1", 0, phash="0000000000000000")
    c2 = _cand("f2", 45, phash="000000000000000f")  # 4 bits apart, <= 90s
    c3 = _cand("f3", 200, phash="0000000000000000")  # > 90s later, same phash

    clusters = cluster_bursts([c3, c1, c2], max_time_delta_seconds=90)
    assert len(clusters) == 2
    assert [c.drive_file.id for c in clusters[0]] == ["f1", "f2"]
    assert [c.drive_file.id for c in clusters[1]] == ["f3"]


def test_cluster_bursts_uses_embedding_similarity_when_phash_differs():
    c1 = _cand("f1", 0, phash="0000000000000000", embedding=[1.0, 0.0, 0.0])
    c2 = _cand("f2", 20, phash="ffffffffffffffff", embedding=[0.99, 0.1, 0.0])
    c3 = _cand("f3", 25, phash="aaaaaaaaaaaaaaaa", embedding=[0.0, 0.0, 1.0])

    clusters = cluster_bursts([c1, c2, c3], max_time_delta_seconds=90)
    assert len(clusters) == 2
    assert [c.drive_file.id for c in clusters[0]] == ["f1", "f2"]
    assert [c.drive_file.id for c in clusters[1]] == ["f3"]


def test_select_winner_prefers_eyes_open_then_sharpness():
    blurry_open = _cand("f1", 0, sharpness=50.0, eyes_open=0.9)
    sharp_closed = _cand("f2", 2, sharpness=900.0, eyes_open=0.1)
    sharp_open = _cand("f3", 4, sharpness=300.0, eyes_open=0.85)

    winner, losers = select_winner([blurry_open, sharp_closed, sharp_open])
    assert winner.drive_file.id == "f3"
    assert {c.drive_file.id for c in losers} == {"f1", "f2"}


def test_cosine_similarity_handles_edge_cases():
    assert cosine_similarity([], []) == 0.0
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == 0.0
    assert abs(cosine_similarity([1.0, 0.0], [1.0, 0.0]) - 1.0) < 1e-6
