"""Hybrid retrieval against real Postgres + pgvector. The fake embedder is not semantic, so
vector hits come from asking with a chunk's exact text; the keyword path covers the rest."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import TestUser
from tests.tutor.conftest import SeedFn
from trail.ai.providers.fake import FakeEmbeddingProvider
from trail.ai.retrieval import retrieve
from trail.db.models import Concept, ConceptMention, SourceStatus

CATS = "Cats sleep for most of the day and nap in sunny spots near windows."
ROCKS = "Granite is an igneous rock that forms from slowly cooling magma underground."
TEA = "Green tea leaves are steamed soon after picking to stop oxidation."


async def test_user_filter_and_keyword_path(
    db_session: AsyncSession,
    user_a: TestUser,
    user_b: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    _, a_chunks = await seed_source(user_a.id, "A notes", [CATS, ROCKS])
    _, b_chunks = await seed_source(user_b.id, "B notes", [TEA, ROCKS])
    res = await retrieve(
        db_session,
        embedder,
        user_id=user_a.id,
        question="igneous granite magma",
        scope={"type": "all"},
    )
    ids = {r.chunk_id for r in res.items}
    assert a_chunks[1].id in ids
    assert not ids & {c.id for c in b_chunks}
    assert res.keyword_hits == 1
    assert all(r.user_id == user_a.id for r in res.items)
    # B asking the same question never sees A's chunk.
    res_b = await retrieve(
        db_session,
        embedder,
        user_id=user_b.id,
        question="igneous granite magma",
        scope={"type": "all"},
    )
    assert not {r.chunk_id for r in res_b.items} & {c.id for c in a_chunks}


async def test_vector_path_with_exact_text_and_rrf_ranks(
    db_session: AsyncSession, user_a: TestUser, embedder: FakeEmbeddingProvider, seed_source: SeedFn
) -> None:
    _, chunks = await seed_source(user_a.id, "S", [CATS, ROCKS, TEA])
    res = await retrieve(
        db_session, embedder, user_id=user_a.id, question=ROCKS, scope={"type": "all"}
    )
    assert res.items[0].chunk_id == chunks[1].id
    assert res.items[0].rank == 1
    assert res.best_cosine is not None
    assert res.best_cosine > 0.99
    assert res.items[0].cosine is not None
    assert [r.rank for r in res.items] == list(range(1, len(res.items) + 1))
    assert res.items == sorted(res.items, key=lambda r: -r.score)


async def test_k_limits_results(
    db_session: AsyncSession, user_a: TestUser, embedder: FakeEmbeddingProvider, seed_source: SeedFn
) -> None:
    await seed_source(
        user_a.id, "S", [f"Filler passage number {i} about nothing." for i in range(12)]
    )
    res = await retrieve(
        db_session, embedder, user_id=user_a.id, question="passage", scope={"type": "all"}, k=5
    )
    assert len(res.items) == 5


async def test_source_scope_and_non_ready_excluded(
    db_session: AsyncSession, user_a: TestUser, embedder: FakeEmbeddingProvider, seed_source: SeedFn
) -> None:
    s1, c1 = await seed_source(user_a.id, "One", [CATS])
    _, c2 = await seed_source(user_a.id, "Two", [ROCKS])
    _, c3 = await seed_source(user_a.id, "Failed", [TEA], status=SourceStatus.FAILED)
    _, c4 = await seed_source(user_a.id, "Busy", [TEA], status=SourceStatus.EMBEDDING)
    everything = "cats granite tea"
    res_all = await retrieve(
        db_session, embedder, user_id=user_a.id, question=TEA, scope={"type": "all"}
    )
    ids = {r.chunk_id for r in res_all.items}
    assert c1[0].id in ids
    assert c2[0].id in ids
    assert not ids & {c3[0].id, c4[0].id}
    res = await retrieve(
        db_session,
        embedder,
        user_id=user_a.id,
        question=everything,
        scope={"type": "source", "id": s1.id},
    )
    assert {r.chunk_id for r in res.items} == {c1[0].id}


async def test_foreign_scope_id_yields_nothing(
    db_session: AsyncSession,
    user_a: TestUser,
    user_b: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    sb, _ = await seed_source(user_b.id, "B", [CATS])
    res = await retrieve(
        db_session,
        embedder,
        user_id=user_a.id,
        question=CATS,
        scope={"type": "source", "id": sb.id},
    )
    assert res.items == []
    assert res.best_cosine is None
    assert res.keyword_hits == 0
    res2 = await retrieve(
        db_session,
        embedder,
        user_id=user_a.id,
        question=CATS,
        scope={"type": "source", "id": uuid.uuid4()},
    )
    assert res2.items == []


async def test_concept_scope_uses_the_concepts_sources(
    db_session: AsyncSession,
    user_a: TestUser,
    user_b: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    s1, c1 = await seed_source(user_a.id, "One", [CATS, TEA])
    _, c2 = await seed_source(user_a.id, "Two", [ROCKS])
    concept = Concept(
        user_id=user_a.id,
        name="Cat sleep",
        normalized_name="cat sleep",
        definition="Cats sleep a lot.",
    )
    db_session.add(concept)
    await db_session.flush()
    db_session.add(
        ConceptMention(
            concept_id=concept.id,
            chunk_id=c1[0].id,
            source_id=s1.id,
            user_id=user_a.id,
            evidence_quote="Cats sleep for most of the day",
        )
    )
    await db_session.flush()
    scope = {"type": "concept", "id": concept.id}
    res = await retrieve(db_session, embedder, user_id=user_a.id, question=CATS, scope=scope)  # type: ignore[arg-type]
    assert {r.chunk_id for r in res.items} == {c1[0].id, c1[1].id}
    assert c2[0].id not in {r.chunk_id for r in res.items}
    # Another user cannot use A's concept id as a scope.
    res_b = await retrieve(db_session, embedder, user_id=user_b.id, question=CATS, scope=scope)  # type: ignore[arg-type]
    assert res_b.items == []


async def test_own_chunk_found_among_thousands_of_nearby_other_user_chunks(
    db_session: AsyncSession,
    user_a: TestUser,
    user_b: TestUser,
    embedder: FakeEmbeddingProvider,
) -> None:
    """W1: the user filter runs after the HNSW scan; iterative scan keeps the user's own,
    farther chunk reachable when other users' chunks crowd the neighbourhood."""
    import random

    from sqlalchemy import insert

    from trail.db.models import Chunk, Source, SourceKind

    query = "zebra quokka narwhal"
    q = embedder.vector(query)
    rng = random.Random(7)

    def near(scale: float) -> list[float]:
        v = [x + rng.gauss(0, scale) for x in q]
        norm = sum(x * x for x in v) ** 0.5
        return [x / norm for x in v]

    sources = {}
    for user, _status in ((user_a, "ready"), (user_b, "ready")):
        src = Source(
            user_id=user.id,
            kind=SourceKind.TEXT_NOTE,
            title=f"S-{user.email}",
            raw_text="x",
            content_hash=f"h-{uuid.uuid4()}",
            char_count=1,
            status=SourceStatus.READY,
        )
        db_session.add(src)
        sources[user.id] = src
    await db_session.flush()
    mine = Chunk(
        user_id=user_a.id,
        source_id=sources[user_a.id].id,
        ordinal=0,
        text="My only passage about something unrelated.",
        token_count=8,
        start_char=0,
        end_char=10,
        embedding=near(0.02),
    )
    db_session.add(mine)
    await db_session.execute(
        insert(Chunk),
        [
            {
                "user_id": user_b.id,
                "source_id": sources[user_b.id].id,
                "ordinal": i,
                "text": f"Other passage number {i}.",
                "token_count": 4,
                "start_char": 0,
                "end_char": 10,
                "embedding": near(0.004),
            }
            for i in range(3000)
        ],
    )
    await db_session.flush()
    res = await retrieve(
        db_session, embedder, user_id=user_a.id, question=query, scope={"type": "all"}
    )
    assert mine.id in {r.chunk_id for r in res.items}
    assert all(r.user_id == user_a.id for r in res.items)
