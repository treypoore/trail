"""Hybrid retrieval for the tutor (AI_SPEC §7.1): vector top 20 + keyword top 20, fused with
reciprocal rank fusion (k=60), top ``k``.

Tenant isolation lives in the SQL: EVERY query filters ``c.user_id = :uid`` (and the source's
``user_id``), plus the scope. Only chunks of ``ready`` sources are searched. A scope id that the
user does not own simply matches nothing (the route layer 404s earlier).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from trail.ai.providers.base import EmbeddingProvider
from trail.logging import get_logger

log = get_logger("trail.ai.retrieval")

HNSW_EF_SEARCH = 80
HNSW_MAX_SCAN_TUPLES = 20000
CANDIDATES = 20
RRF_K = 60
DEFAULT_K = 8


class ScopeAll(TypedDict):
    type: Literal["all"]


class ScopeRef(TypedDict):
    type: Literal["source", "concept"]
    id: uuid.UUID


Scope = ScopeAll | ScopeRef


@dataclass(slots=True)
class Retrieved:
    chunk_id: uuid.UUID
    source_id: uuid.UUID
    source_title: str
    ordinal: int
    text: str
    score: float  # RRF score
    rank: int  # 1-based position in the fused list
    cosine: float | None  # None when the chunk came only from the keyword list
    user_id: uuid.UUID | None = None  # the owner, as read from the row (asserted by the guard)


@dataclass(slots=True)
class RetrievalResult:
    items: list[Retrieved]
    best_cosine: float | None  # best vector similarity in scope, None when nothing embedded
    keyword_hits: int
    scope: dict[str, Any] = field(default_factory=lambda: {"type": "all"})


_BASE = """
FROM app.chunks c
JOIN app.sources s ON s.id = c.source_id AND s.user_id = c.user_id
WHERE c.user_id = :uid AND s.user_id = :uid AND s.status = 'ready'
"""
_SCOPE_SQL = {
    "all": "",
    "source": " AND c.source_id = :scope_id",
    "concept": (
        " AND c.source_id IN (SELECT cm.source_id FROM app.concept_mentions cm"
        " WHERE cm.concept_id = :scope_id AND cm.user_id = :uid)"
    ),
}
_COLS = "c.id, c.source_id, c.user_id, s.title, c.ordinal, c.text"


async def _enable_iterative_scan(session: AsyncSession) -> None:
    """The user_id filter runs AFTER the HNSW scan, so in a shared table a user could get few or
    no vector hits. pgvector >= 0.8.0 keeps scanning until enough rows pass the filter
    (``hnsw.iterative_scan``, bounded by ``hnsw.max_scan_tuples``). Older pgvector rejects the
    setting: it is tried in a savepoint and skipped, never fatal."""
    try:
        async with session.begin_nested():
            await session.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
            await session.execute(
                text(f"SET LOCAL hnsw.max_scan_tuples = {int(HNSW_MAX_SCAN_TUPLES)}")
            )
    except DBAPIError:
        log.warning("hnsw_iterative_scan_unavailable")


def vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in vec) + "]"


def parse_scope(raw: Any) -> Scope:
    """Thread ``scope`` JSON -> Scope. Anything malformed falls back to ``all`` (never wider
    than the user's own data: every query is still filtered by user_id)."""
    if isinstance(raw, dict) and raw.get("type") in ("source", "concept"):
        try:
            return {"type": raw["type"], "id": uuid.UUID(str(raw["id"]))}
        except (KeyError, ValueError):
            return {"type": "all"}
    return {"type": "all"}


async def retrieve(
    session: AsyncSession,
    embedder: EmbeddingProvider,
    *,
    user_id: uuid.UUID,
    question: str,
    scope: Scope,
    k: int = DEFAULT_K,
    query_vector: list[float] | None = None,
) -> RetrievalResult:
    """Hybrid search. ``query_vector`` lets the caller embed (and log) the question itself."""
    if query_vector is None:
        query_vector = (await embedder.embed([question])).vectors[0]
    scope_type = scope["type"]
    params: dict[str, Any] = {"uid": user_id}
    if scope_type != "all":
        params["scope_id"] = scope["id"]  # type: ignore[typeddict-item]
    scope_sql = _SCOPE_SQL[scope_type]

    await session.execute(text(f"SET LOCAL hnsw.ef_search = {int(HNSW_EF_SEARCH)}"))
    await _enable_iterative_scan(session)
    vec_rows = (
        await session.execute(
            text(
                f"SELECT {_COLS}, 1 - (c.embedding <=> CAST(:q AS vector)) AS cos {_BASE}"
                f" AND c.embedding IS NOT NULL{scope_sql}"
                f" ORDER BY c.embedding <=> CAST(:q AS vector) LIMIT {CANDIDATES}"
            ),
            {**params, "q": vector_literal(query_vector)},
        )
    ).all()
    kw_rows = (
        await session.execute(
            text(
                f"SELECT {_COLS}, ts_rank_cd(c.tsv, websearch_to_tsquery('english', :qt)) AS rk"
                f" {_BASE} AND c.tsv @@ websearch_to_tsquery('english', :qt){scope_sql}"
                f" ORDER BY rk DESC, c.id LIMIT {CANDIDATES}"
            ),
            {**params, "qt": question},
        )
    ).all()

    fused: dict[uuid.UUID, dict[str, Any]] = {}
    for rank, row in enumerate(vec_rows, start=1):
        entry = fused.setdefault(row.id, {"row": row, "score": 0.0, "cos": None})
        entry["score"] += 1.0 / (RRF_K + rank)
        entry["cos"] = float(row.cos)
    for rank, row in enumerate(kw_rows, start=1):
        entry = fused.setdefault(row.id, {"row": row, "score": 0.0, "cos": None})
        entry["score"] += 1.0 / (RRF_K + rank)
    ordered = sorted(fused.values(), key=lambda e: (-e["score"], str(e["row"].id)))[:k]
    items = [
        Retrieved(
            chunk_id=e["row"].id,
            source_id=e["row"].source_id,
            source_title=e["row"].title or "Untitled source",
            ordinal=e["row"].ordinal,
            text=e["row"].text,
            score=e["score"],
            rank=i,
            cosine=e["cos"],
            user_id=e["row"].user_id,
        )
        for i, e in enumerate(ordered, start=1)
    ]
    best = float(vec_rows[0].cos) if vec_rows else None
    return RetrievalResult(
        items=items,
        best_cosine=best,
        keyword_hits=len(kw_rows),
        scope={
            "type": scope_type,
            **({"id": str(params["scope_id"])} if "scope_id" in params else {}),
        },
    )
