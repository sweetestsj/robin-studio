"""Burst near-duplicate clustering and sharpest/eyes-open winner selection."""
from __future__ import annotations

import math

from .image_ops import hamming_distance
from .models import PhotoCandidate


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not vec_a or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def are_near_duplicates(
    a: PhotoCandidate,
    b: PhotoCandidate,
    *,
    max_time_delta_seconds: int = 90,
    max_phash_distance: int = 12,
    min_embedding_similarity: float = 0.88,
) -> bool:
    """Return True if two photos were taken within `max_time_delta_seconds` and look alike."""
    delta = abs((b.taken_at - a.taken_at).total_seconds())
    if delta > max_time_delta_seconds:
        return False

    if hamming_distance(a.phash, b.phash) <= max_phash_distance:
        return True

    if a.embedding and b.embedding:
        if cosine_similarity(a.embedding, b.embedding) >= min_embedding_similarity:
            return True

    return False


def cluster_bursts(
    candidates: list[PhotoCandidate],
    *,
    max_time_delta_seconds: int = 90,
    max_phash_distance: int = 12,
    min_embedding_similarity: float = 0.88,
) -> list[list[PhotoCandidate]]:
    """Group photo candidates into burst clusters of near-duplicates.

    Candidates are sorted chronologically by `taken_at` (tie-broken by `drive_file.id`).
    A candidate joins the most recent compatible cluster if it is a near-duplicate of
    at least one member in that cluster.
    """
    if not candidates:
        return []

    ordered = sorted(candidates, key=lambda c: (c.taken_at, c.drive_file.id))
    clusters: list[list[PhotoCandidate]] = []

    for cand in ordered:
        placed = False
        # Check recent clusters whose latest timestamp is within the burst window
        for cluster in reversed(clusters):
            if (cand.taken_at - cluster[-1].taken_at).total_seconds() > max_time_delta_seconds:
                break
            if any(
                are_near_duplicates(
                    member,
                    cand,
                    max_time_delta_seconds=max_time_delta_seconds,
                    max_phash_distance=max_phash_distance,
                    min_embedding_similarity=min_embedding_similarity,
                )
                for member in cluster
            ):
                cluster.append(cand)
                placed = True
                break
        if not placed:
            clusters.append([cand])

    return clusters


def select_winner(
    cluster: list[PhotoCandidate],
    *,
    eyes_open_threshold: float = 0.5,
) -> tuple[PhotoCandidate, list[PhotoCandidate]]:
    """Pick 1 sharpest, eyes-open winner from a burst cluster.

    Candidates with `eyes_open_score >= eyes_open_threshold` always outrank
    eyes-closed shots; within the same tier, higher sharpness wins (tie-broken
    by higher `eyes_open_score`, then lexicographically smaller `drive_file.id`).
    """
    if not cluster:
        raise ValueError("Cannot select a winner from an empty cluster")

    def _score(c: PhotoCandidate) -> tuple[int, float, float]:
        return (
            1 if c.eyes_open_score >= eyes_open_threshold else 0,
            c.sharpness,
            c.eyes_open_score,
        )

    winner = max(cluster, key=_score)
    top_tuple = _score(winner)
    tied = [c for c in cluster if _score(c) == top_tuple]
    winner = min(tied, key=lambda c: c.drive_file.id)
    losers = [c for c in cluster if c.drive_file.id != winner.drive_file.id]
    return winner, losers
