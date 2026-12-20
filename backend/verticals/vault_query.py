"""Shared semantic Vault query interface used by 카드뉴스 (M4) and 시네마틱 (M5)."""
from __future__ import annotations

import io
import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

import boto3
import psycopg
from PIL import Image, ImageDraw

DEFAULT_RECENCY_WEIGHT = 0.80
DEFAULT_RECENCY_HALF_LIFE_DAYS = 90.0
DEFAULT_RECENT_WINDOW_DAYS = 180


def get_recency_weight() -> float:
    raw = os.getenv("ROBIN_RECENCY_WEIGHT")
    if raw is None:
        return DEFAULT_RECENCY_WEIGHT
    try:
        return max(0.0, float(raw))
    except ValueError:
        return DEFAULT_RECENCY_WEIGHT


def get_recency_half_life_days() -> float:
    raw = os.getenv("ROBIN_RECENCY_HALF_LIFE_DAYS")
    if raw is None:
        return DEFAULT_RECENCY_HALF_LIFE_DAYS
    try:
        return max(1.0, float(raw))
    except ValueError:
        return DEFAULT_RECENCY_HALF_LIFE_DAYS


def get_recent_window_days() -> int:
    raw = os.getenv("ROBIN_RECENT_WINDOW_DAYS")
    if raw is None:
        return DEFAULT_RECENT_WINDOW_DAYS
    try:
        return max(0, int(raw))
    except ValueError:
        return DEFAULT_RECENT_WINDOW_DAYS


def _normalize_dt(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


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
    caption: str | None = None
    vector_similarity: float | None = None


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
        haystack = " ".join(
            [*(t.lower() for t in cand.tags), (cand.mood or "").lower(), (cand.caption or "").lower()]
        )
        if any(term in haystack for term in negative_terms):
            continue
        filtered.append(cand)
    return filtered or candidates


_LOCATION_LEXICON: dict[str, tuple[str, ...]] = {
    "놀이터": ("놀이터", "playground", "slide", "미끄럼틀", "그네", "swing", "outdoor", "야외", "park", "공원"),
    "공원": ("공원", "park", "outdoor", "야외", "산책", "grass", "잔디", "trees", "nature"),
    "바다": ("바다", "해변", "beach", "ocean", "sea", "sand", "모래"),
    "해변": ("해변", "바다", "beach", "ocean", "sea", "sand"),
    "카페": ("카페", "cafe", "coffee", "커피"),
    "집": ("집", "거실", "방", "home", "indoor", "living room", "bed", "침대"),
    "목욕": ("목욕", "욕조", "bath", "tub", "water", "물놀이"),
    "식당": ("식당", "restaurant", "dining", "밥", "식사"),
    "산책": ("산책", "유모차", "stroller", "walk", "outdoor", "야외", "공원"),
    "유모차": ("유모차", "stroller", "walk", "outdoor", "산책"),
    "동물원": ("동물원", "zoo", "animal", "동물"),
    "여행": ("여행", "travel", "trip", "car", "차", "outdoor"),
    "무대": ("무대", "stage", "idol", "star", "spotlight", "연예인"),
}

_OBJECT_LEXICON: dict[str, tuple[str, ...]] = {
    "미끄럼틀": ("미끄럼틀", "slide", "playground", "놀이터"),
    "그네": ("그네", "swing", "playground", "놀이터"),
    "장난감": ("장난감", "toy", "toys", "play", "블록"),
    "책": ("책", "book", "reading", "독서"),
    "밥": ("밥", "이유식", "식사", "간식", "음식", "food", "eating", "eat", "meal", "snack", "feeding", "highchair", "spoon"),
    "먹": ("먹", "밥", "이유식", "식사", "간식", "음식", "food", "eating", "eat", "meal", "snack", "feeding", "highchair", "spoon", "fruit", "과일", "딸기", "수박", "빵", "아이스크림"),
    "음식": ("음식", "밥", "이유식", "식사", "간식", "food", "eating", "eat", "meal", "snack", "feeding"),
    "과일": ("과일", "딸기", "수박", "fruit", "eating", "snack", "food"),
    "딸기": ("딸기", "strawberry", "fruit", "과일", "eating", "snack", "food"),
    "수박": ("수박", "watermelon", "fruit", "과일", "eating", "snack", "food"),
    "아이스크림": ("아이스크림", "ice cream", "dessert", "snack", "eating", "food"),
    "빵": ("빵", "bread", "bakery", "snack", "eating", "food"),
    "이유식": ("이유식", "밥", "food", "eating", "spoon", "meal", "feeding", "highchair"),
    "간식": ("간식", "snack", "food", "eating"),
    "모자": ("모자", "hat", "cap", "bucket hat"),
    "꽃": ("꽃", "flower", "flowers", "blossom"),
    "강아지": ("강아지", "dog", "puppy", "pet"),
    "고양이": ("고양이", "cat", "kitten", "pet"),
    "인형": ("인형", "doll", "plush", "teddy"),
    "케이크": ("케이크", "cake", "birthday"),
    "공": ("공", "ball", "play"),
    "물놀이": ("물놀이", "수영", "pool", "swim", "water", "bath"),
    "아빠": ("아빠", "dad", "father"),
    "엄마": ("엄마", "mom", "mother"),
}

_EMOTION_LEXICON: dict[str, tuple[str, ...]] = {
    "즐거": ("happy", "joy", "joyful", "smiling", "smile", "laugh", "laughing", "cheerful", "playful", "웃음", "행복", "즐거움", "미소"),
    "신나": ("excited", "happy", "joy", "playful", "laugh", "smiling", "신남", "웃음"),
    "재미": ("fun", "playful", "happy", "laugh", "smiling", "웃음"),
    "행복": ("happy", "warm", "joy", "smiling", "smile", "행복", "미소"),
    "웃": ("smile", "smiling", "laugh", "laughing", "happy", "웃음", "미소"),
    "울": ("cry", "crying", "sad", "pout", "울음"),
    "졸": ("sleep", "sleeping", "nap", "sleepy", "cozy", "낮잠", "수면"),
    "잠": ("sleep", "sleeping", "nap", "bed", "cozy", "낮잠", "수면"),
    "놀란": ("surprised", "curious", "호기심"),
    "집중": ("focused", "curious", "serious", "집중"),
}

_EVENT_LEXICON: dict[str, tuple[str, ...]] = {
    "백일": ("백일", "100일", "100-day", "100 days", "baekil"),
    "100일": ("백일", "100일", "100-day", "100 days", "baekil"),
    "돌": ("돌", "돌잔치", "first birthday", "birthday", "생일"),
    "생일": ("생일", "birthday", "cake", "케이크", "돌잔치"),
    "크리스마스": ("크리스마스", "christmas", "santa", "tree"),
    "한복": ("한복", "hanbok", "설날", "추석", "traditional"),
}

_CEREMONIAL_EVENT_TAGS: tuple[str, ...] = (
    "백일",
    "100일",
    "100-day",
    "100 days",
    "baekil",
    "돌잔치",
    "first birthday",
    "한복",
    "hanbok",
    "christmas",
    "크리스마스",
)

_THROWBACK_TERMS: tuple[str, ...] = (
    "신생아",
    "갓난",
    "아기 때",
    "아기때",
    "어릴 때",
    "어릴때",
    "어렸을",
    "옛날",
    "예전",
    "초창기",
    "처음",
    "태어난",
    "출산",
    "조리원",
    "초음파",
    "배냇",
    "백일",
    "100일",
    "돌잔치",
    "돌 때",
    "돌때",
    "추억",
    "newborn",
    "infant",
    "baby era",
    "throwback",
    "early days",
    "first day",
    "100-day",
    "100 days",
    "first birthday",
    "ultrasound",
    "memories",
)

_STOP_WORDS: set[str] = {
    "로빈",
    "로빈이",
    "로빈이가",
    "로빈이의",
    "로빈이는",
    "만화",
    "네컷",
    "로빈네컷",
    "사진",
    "이야기",
    "에서",
    "하는",
    "되는",
    "있는",
    "우리",
    "오늘",
    "귀여운",
}


@dataclass(frozen=True)
class QueryFacets:
    """Structured location, object, emotion, event, and negation facets extracted from a user prompt."""

    positive_query: str
    locations: list[str]
    objects: list[str]
    emotions: list[str]
    events: list[str]
    keywords: list[str]
    negative_terms: list[str]
    is_throwback: bool = False


def extract_query_facets(prompt: str) -> QueryFacets:
    """Extract location, object, emotion, event, keyword, and negation facets from a Korean/English prompt."""
    positive_query, negative_terms = parse_query_negations(prompt)
    lowered = positive_query.lower()

    def _match_lexicon(lexicon: dict[str, tuple[str, ...]]) -> list[str]:
        found: list[str] = []
        for stem, syns in lexicon.items():
            if stem in lowered:
                found.extend(syns)
        return list(dict.fromkeys(found))

    locations = _match_lexicon(_LOCATION_LEXICON)
    objects = _match_lexicon(_OBJECT_LEXICON)
    emotions = _match_lexicon(_EMOTION_LEXICON)
    events = _match_lexicon(_EVENT_LEXICON)
    is_throwback = any(term in lowered for term in _THROWBACK_TERMS)

    raw_tokens = _re.findall(r"[가-힣a-zA-Z0-9]{2,}", lowered)
    keywords = [tok for tok in dict.fromkeys(raw_tokens) if tok not in _STOP_WORDS]

    return QueryFacets(
        positive_query=positive_query,
        locations=locations,
        objects=objects,
        emotions=emotions,
        events=events,
        keywords=keywords,
        negative_terms=negative_terms,
        is_throwback=is_throwback,
    )


def score_candidate_hybrid(
    candidate: VaultCandidate,
    facets: QueryFacets,
    *,
    vector_rank: int = 0,
    total_candidates: int = 1,
    anchor_dt: datetime | None = None,
    recency_weight: float | None = None,
    recency_half_life_days: float | None = None,
) -> float:
    """Score a VaultCandidate combining semantic similarity + facet matches + recency bonus - mismatched event penalty."""
    haystack = " ".join(
        [
            *(t.lower() for t in candidate.tags),
            (candidate.mood or "").lower(),
            (candidate.age_label or "").lower(),
            (candidate.caption or "").lower(),
        ]
    )

    # Base semantic similarity: use real pgvector cosine similarity when available,
    # falling back to rank-derived score (1.0 -> 0.55) for in-memory/test queries.
    if candidate.vector_similarity is not None:
        score = max(0.0, min(1.0, float(candidate.vector_similarity)))
    else:
        score = 1.0 - (vector_rank / max(total_candidates, 1)) * 0.45

    if facets.locations and any(term in haystack for term in facets.locations):
        score += 0.90
    if facets.objects and any(term in haystack for term in facets.objects):
        score += 0.70
    if facets.emotions and any(term in haystack for term in facets.emotions):
        score += 0.35
    if facets.events and any(term in haystack for term in facets.events):
        score += 0.90

    kw_hits = sum(1 for kw in facets.keywords if kw in haystack)
    score += min(kw_hits * 0.25, 0.50)

    # Exponential-decay recency bonus anchored dynamically to the newest available photo
    # so incremental indexing shifts recency forward automatically without re-indexing.
    # Automatically disabled when the prompt asks for a throwback/baby era.
    eff_weight = get_recency_weight() if recency_weight is None else recency_weight
    eff_half_life = (
        get_recency_half_life_days() if recency_half_life_days is None else recency_half_life_days
    )
    if (
        eff_weight > 0.0
        and not facets.is_throwback
        and anchor_dt is not None
        and candidate.taken_at is not None
    ):
        age_days = max(
            0.0,
            (_normalize_dt(anchor_dt) - _normalize_dt(candidate.taken_at)).total_seconds() / 86400.0,
        )
        score += eff_weight * math.pow(2.0, -age_days / max(eff_half_life, 1.0))

    # Penalize strong ceremonial event photos (e.g. 백일잔치, 돌잔치) when prompt did NOT ask for an event
    if not facets.events and any(tag in haystack for tag in _CEREMONIAL_EVENT_TAGS):
        score -= 0.60

    return score


def rerank_candidates_hybrid(
    candidates: list[VaultCandidate],
    prompt: str,
    *,
    top_k: int = 6,
    min_hours_apart: float = 2.0,
    jitter: float = 0.10,
    exclude_unrelated_events: bool = True,
    recency_weight: float | None = None,
    recency_half_life_days: float | None = None,
) -> list[VaultCandidate]:
    """Hybrid keyword+vector+recency reranking with mild jitter for variety, event guard, and burst diversity."""
    import random

    if not candidates:
        return []
    facets = extract_query_facets(prompt)
    filtered = filter_negated_candidates(candidates, facets.negative_terms)

    # Hard-exclude ceremonial event photos (e.g. 백일잔치, 돌잔치) when prompt didn't ask for an event
    # and we have enough non-event candidates to satisfy top_k.
    if exclude_unrelated_events and not facets.events:
        non_event = [
            c
            for c in filtered
            if not any(
                tag
                in " ".join(
                    [*(t.lower() for t in c.tags), (c.mood or "").lower(), (c.caption or "").lower()]
                )
                for tag in _CEREMONIAL_EVENT_TAGS
            )
        ]
        if len(non_event) >= top_k:
            filtered = non_event

    anchor_dt = max(
        (_normalize_dt(c.taken_at) for c in filtered if c.taken_at is not None),
        default=None,
    )

    total = len(filtered)
    scored: list[tuple[float, VaultCandidate]] = []
    for idx, cand in enumerate(filtered):
        base = score_candidate_hybrid(
            cand,
            facets,
            vector_rank=idx,
            total_candidates=total,
            anchor_dt=anchor_dt,
            recency_weight=recency_weight,
            recency_half_life_days=recency_half_life_days,
        )
        noise = random.uniform(-jitter, jitter) if jitter > 0 else 0.0
        scored.append((base + noise, cand))
    scored.sort(key=lambda item: item[0], reverse=True)
    ordered = [cand for _, cand in scored]
    return select_diverse_candidates(ordered, top_k, min_hours_apart=min_hours_apart)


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
        self._schema_checked = False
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
        sim = float(row[10]) if len(row) > 10 and row[10] is not None else None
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
            caption=str(row[9]) if len(row) > 9 and row[9] else None,
            vector_similarity=sim,
        )

    def search(
        self,
        prompt: str,
        *,
        limit: int = 10,
        exclude_ids: set[int] | None = None,
    ) -> list[VaultCandidate]:
        facets = extract_query_facets(prompt)
        positive_query = facets.positive_query
        neg_terms = facets.negative_terms
        excluded = list(exclude_ids or [])
        fetch_limit = max(limit * 3, 24) if neg_terms else limit
        recent_window_days = get_recent_window_days()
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
                if not self._schema_checked:
                    cur.execute("ALTER TABLE vault_assets ADD COLUMN IF NOT EXISTS caption TEXT")
                    cur.execute(
                        "CREATE INDEX IF NOT EXISTS idx_vault_assets_taken_at ON vault_assets (taken_at)"
                    )
                    conn.commit()
                    self._schema_checked = True
                if vec_literal:
                    use_dual_pool = not facets.is_throwback and recent_window_days > 0 and fetch_limit >= 4
                    if use_dual_pool:
                        recent_limit = max(int(fetch_limit * 0.40), 1)
                        all_time_limit = max(fetch_limit - recent_limit, 1)
                    else:
                        all_time_limit = fetch_limit
                        recent_limit = 0

                    # Pool A: All-time semantic top-K
                    cur.execute(
                        """
                        SELECT id, drive_file_id, s3_key, source_type, tags, mood, age_label, face_bbox, taken_at, caption,
                               1.0 - (embedding <=> %s::vector) AS similarity
                        FROM vault_assets
                        WHERE (%s::bigint[] IS NULL OR NOT (id = ANY(%s::bigint[])))
                          AND embedding IS NOT NULL
                        ORDER BY embedding <=> %s::vector
                        LIMIT %s
                        """,
                        (vec_literal, excluded or None, excluded or None, vec_literal, all_time_limit),
                    )
                    all_time_rows = cur.fetchall()

                    merged_rows: list[tuple[Any, ...]] = list(all_time_rows)
                    seen_ids = {int(r[0]) for r in all_time_rows}

                    # Pool B: Recent-window semantic top-K anchored dynamically to MAX(taken_at)
                    # Guarantees newly indexed recent photos are never starved out as Vault grows.
                    if recent_limit > 0:
                        cur.execute(
                            """
                            WITH anchor AS (
                                SELECT MAX(taken_at) AS max_taken_at
                                FROM vault_assets
                                WHERE taken_at IS NOT NULL
                            )
                            SELECT v.id, v.drive_file_id, v.s3_key, v.source_type, v.tags, v.mood, v.age_label,
                                   v.face_bbox, v.taken_at, v.caption,
                                   1.0 - (v.embedding <=> %s::vector) AS similarity
                            FROM vault_assets v, anchor a
                            WHERE (%s::bigint[] IS NULL OR NOT (v.id = ANY(%s::bigint[])))
                              AND v.embedding IS NOT NULL
                              AND a.max_taken_at IS NOT NULL
                              AND v.taken_at >= a.max_taken_at - make_interval(days => %s)
                            ORDER BY v.embedding <=> %s::vector
                            LIMIT %s
                            """,
                            (
                                vec_literal,
                                excluded or None,
                                excluded or None,
                                recent_window_days,
                                vec_literal,
                                recent_limit,
                            ),
                        )
                        for row in cur.fetchall():
                            row_id = int(row[0])
                            if row_id not in seen_ids:
                                seen_ids.add(row_id)
                                merged_rows.append(row)

                    results = [self._row_to_candidate(r) for r in merged_rows]
                else:
                    cur.execute(
                        """
                        SELECT id, drive_file_id, s3_key, source_type, tags, mood, age_label, face_bbox, taken_at, caption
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
