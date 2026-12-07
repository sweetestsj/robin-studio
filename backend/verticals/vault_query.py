"""Shared semantic Vault query interface used by 카드뉴스 (M4) and 시네마틱 (M5)."""
from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

import boto3
import psycopg
from PIL import Image, ImageDraw


@dataclass(frozen=True)
class VaultCandidate:
    """A photo or video_thumbnail asset retrieved from the Shared Vault."""

    asset_id: int
    drive_file_id: str
    s3_key: str
    source_type: str  # 'photo' | 'video_thumbnail'
    taken_at: datetime | None = None
    tags: list[str] = field(default_factory=list)
    mood: str | None = None
    age_label: str | None = None
    face_bbox: dict[str, float] | None = None
    image_bytes: bytes | None = None


class VaultQuery(Protocol):
    def search(
        self,
        prompt: str,
        *,
        limit: int = 10,
        exclude_ids: set[int] | None = None,
    ) -> list[VaultCandidate]: ...

    def load_image_bytes(self, candidate: VaultCandidate) -> bytes: ...


def make_fallback_photo_bytes(
    size: tuple[int, int] = (1080, 1350),
    *,
    accent: tuple[int, int, int] = (255, 196, 210),
) -> bytes:
    """Generate a clean text-free pastel photo placeholder when the Vault is empty."""
    img = Image.new("RGB", size, (255, 245, 236))
    draw = ImageDraw.Draw(img)
    w, h = size
    draw.ellipse([-w // 4, int(h * 0.52), int(w * 0.85), int(h * 1.15)], fill=accent)
    draw.ellipse([int(w * 0.25), int(h * 0.62), int(w * 1.25), int(h * 1.2)], fill=(255, 224, 180))
    draw.ellipse([int(w * 0.68), int(h * 0.1), int(w * 0.88), int(h * 0.1) + int(w * 0.2)], fill=(255, 234, 150))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def select_diverse_candidates(
    candidates: list[VaultCandidate],
    count: int,
    *,
    min_hours_apart: float = 2.0,
) -> list[VaultCandidate]:
    """Pick up to `count` top-ranked candidates from distinct moments (>= min_hours_apart).

    Prevents selecting two near-identical photos from the same event/burst.
    Backfills from remaining candidates if fewer than `count` satisfy the strict gap.
    """
    if count <= 0 or not candidates:
        return []
    min_seconds = min_hours_apart * 3600.0
    chosen: list[VaultCandidate] = []
    chosen_ids: set[int] = set()

    for cand in candidates:
        if len(chosen) >= count:
            break
        if cand.taken_at is not None and any(
            c.taken_at is not None
            and abs((cand.taken_at - c.taken_at).total_seconds()) < min_seconds
            for c in chosen
        ):
            continue
        chosen.append(cand)
        chosen_ids.add(cand.asset_id)

    if len(chosen) < count:
        for cand in candidates:
            if len(chosen) >= count:
                break
            if cand.asset_id not in chosen_ids:
                chosen.append(cand)
                chosen_ids.add(cand.asset_id)
    return chosen


import re as _re

_NEGATION_RE = _re.compile(
    r"([가-힣a-zA-Z0-9]+?)(?:사진|이미지|컷)?\s*(?:은|는|이|가)?\s*(?:쓰지\s*말\S*|쓰지\s*마\S*|제외\S*|빼고|말고|사용하지\s*말\S*)"
)
_NEGATION_SYNONYMS: dict[str, tuple[str, ...]] = {
    "백일": ("백일", "100일", "100-day", "100 days", "baekil", "돌잔치"),
    "돌": ("돌", "돌잔치", "first birthday"),
}


def parse_query_negations(prompt: str) -> tuple[str, list[str]]:
    """Strip Korean negation clauses from a search prompt and return `(positive_query, negative_terms)`."""
    neg_terms: list[str] = []

    def _collect(match: _re.Match[str]) -> str:
        stem = match.group(1).strip().lower()
        if stem:
            neg_terms.append(stem)
            for key, syns in _NEGATION_SYNONYMS.items():
                if key in stem:
                    neg_terms.extend(syns)
        return " "

    cleaned = _NEGATION_RE.sub(_collect, prompt)
    positive = " ".join(cleaned.split()).strip(" .,") or prompt
    return positive, list(dict.fromkeys(neg_terms))


def filter_negated_candidates(
    candidates: list[VaultCandidate],
    negative_terms: list[str],
) -> list[VaultCandidate]:
    """Exclude any VaultCandidate whose tags or mood contain a negated term."""
    if not negative_terms:
        return candidates
    filtered: list[VaultCandidate] = []
    for cand in candidates:
        haystack = " ".join([*(t.lower() for t in cand.tags), (cand.mood or "").lower()])
        if any(term in haystack for term in negative_terms):
            continue
        filtered.append(cand)
    return filtered or candidates


class InMemoryVaultQuery:
    """Hermetic in-memory Vault query for unit/integration tests and zero-DB dev."""

    def __init__(self, candidates: list[VaultCandidate] | None = None) -> None:
        self._candidates: list[VaultCandidate] = list(candidates or [])

    def add(self, candidate: VaultCandidate) -> None:
        self._candidates.append(candidate)

    @staticmethod
    def _relevance_score(prompt: str, cand: VaultCandidate) -> tuple[int, int]:
        tokens = {tok.lower() for tok in prompt.replace(",", " ").split() if tok.strip()}
        haystack = [t.lower() for t in cand.tags]
        if cand.mood:
            haystack.append(cand.mood.lower())
        if cand.age_label:
            haystack.append(cand.age_label.lower())
        hits = 0
        for tok in tokens:
            if any(tok in h or h in tok for h in haystack):
                hits += 1
        return (hits, -cand.asset_id)

    def search(
        self,
        prompt: str,
        *,
        limit: int = 10,
        exclude_ids: set[int] | None = None,
    ) -> list[VaultCandidate]:
        positive_query, neg_terms = parse_query_negations(prompt)
        excluded = exclude_ids or set()
        pool = [c for c in self._candidates if c.asset_id not in excluded]
        pool = filter_negated_candidates(pool, neg_terms)
        pool.sort(key=lambda c: self._relevance_score(positive_query, c), reverse=True)
        return pool[:limit]

    def load_image_bytes(self, candidate: VaultCandidate) -> bytes:
        if candidate.image_bytes is not None:
            return candidate.image_bytes
        return make_fallback_photo_bytes()


class PostgresS3VaultQuery:
    """Production Vault query backed by Postgres `pgvector` + S3/MinIO/R2."""

    def __init__(
        self,
        *,
        database_url: str,
        s3_endpoint_url: str,
        s3_access_key: str,
        s3_secret_key: str,
        s3_bucket: str,
        embed_fn=None,
    ) -> None:
        self._database_url = database_url
        self._bucket = s3_bucket
        self._embed_fn = embed_fn
        self._s3 = boto3.client(
            "s3",
            endpoint_url=s3_endpoint_url,
            aws_access_key_id=s3_access_key,
            aws_secret_access_key=s3_secret_key,
        )

    @staticmethod
    def _row_to_candidate(row: tuple[Any, ...]) -> VaultCandidate:
        tags_raw = row[4]
        tags = tags_raw if isinstance(tags_raw, list) else json.loads(tags_raw or "[]")
        bbox_raw = row[7]
        face_bbox = bbox_raw if isinstance(bbox_raw, dict) else (json.loads(bbox_raw) if bbox_raw else None)
        return VaultCandidate(
            asset_id=int(row[0]),
            drive_file_id=str(row[1] or ""),
            s3_key=str(row[2]),
            source_type=str(row[3]),
            taken_at=row[8],
            tags=[str(t) for t in tags],
            mood=row[5],
            age_label=row[6],
            face_bbox=face_bbox,
        )

    def search(
        self,
        prompt: str,
        *,
        limit: int = 10,
        exclude_ids: set[int] | None = None,
    ) -> list[VaultCandidate]:
        positive_query, neg_terms = parse_query_negations(prompt)
        excluded = list(exclude_ids or [])
        fetch_limit = max(limit * 3, 24) if neg_terms else limit
        vec_literal: str | None = None
        if self._embed_fn is not None:
            try:
                vec = self._embed_fn(positive_query)
                if vec:
                    vec_literal = "[" + ",".join(f"{v:.6f}" for v in vec) + "]"
            except Exception:
                vec_literal = None

        with psycopg.connect(self._database_url) as conn:
            with conn.cursor() as cur:
                if vec_literal:
                    cur.execute(
                        """
                        SELECT id, drive_file_id, s3_key, source_type, tags, mood, age_label, face_bbox, taken_at
                        FROM vault_assets
                        WHERE (%s::bigint[] IS NULL OR NOT (id = ANY(%s::bigint[])))
                          AND embedding IS NOT NULL
                        ORDER BY embedding <=> %s::vector
                        LIMIT %s
                        """,
                        (excluded or None, excluded or None, vec_literal, fetch_limit),
                    )
                else:
                    cur.execute(
                        """
                        SELECT id, drive_file_id, s3_key, source_type, tags, mood, age_label, face_bbox, taken_at
                        FROM vault_assets
                        WHERE (%s::bigint[] IS NULL OR NOT (id = ANY(%s::bigint[])))
                        ORDER BY taken_at DESC NULLS LAST, id DESC
                        LIMIT %s
                        """,
                        (excluded or None, excluded or None, fetch_limit),
                    )
                results = [self._row_to_candidate(r) for r in cur.fetchall()]
        results = filter_negated_candidates(results, neg_terms)
        return results[:limit]

    def load_image_bytes(self, candidate: VaultCandidate) -> bytes:
        if candidate.image_bytes is not None:
            return candidate.image_bytes
        resp = self._s3.get_object(Bucket=self._bucket, Key=candidate.s3_key)
        return resp["Body"].read()
