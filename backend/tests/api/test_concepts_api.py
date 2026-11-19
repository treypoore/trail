"""``/api/v1/concepts`` API tests, plus repository-level AC3.3 and AC3.4 checks."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from trail.db.models import (
    Card,
    CardType,
    Chunk,
    Concept,
    ConceptEdge,
    ConceptMention,
    ConceptStatus,
    Correction,
    EdgeOrigin,
    RelationType,
    Source,
    SourceKind,
    SourceStatus,
)
from trail.db.repositories.concepts import ConceptRepository, NewMention
from trail.db.repositories.sources import SourceRepository

from ..conftest import TestUser

URL = "/api/v1/concepts"


async def _source(session: AsyncSession, user: TestUser, title: str = "Source") -> Source:
    source = Source(
        user_id=user.id,
        kind=SourceKind.TEXT_NOTE,
        title=title,
        raw_text="x",
        status=SourceStatus.READY,
    )
    session.add(source)
    await session.flush()
    return source


async def _chunk(session: AsyncSession, user: TestUser, source: Source, ordinal: int = 0) -> Chunk:
    chunk = Chunk(
        user_id=user.id,
        source_id=source.id,
        ordinal=ordinal,
        text=f"Chunk {ordinal} about spacing.",
        token_count=5,
        start_char=0,
        end_char=20,
    )
    session.add(chunk)
    await session.flush()
    return chunk


async def _concept(
    session: AsyncSession,
    user: TestUser,
    name: str,
    *,
    importance: int = 3,
    chunks: Sequence[Chunk] = (),
    definition_chunk: Chunk | None = None,
) -> Concept:
    concept = Concept(
        user_id=user.id,
        name=name,
        normalized_name=name.lower(),
        definition=f"{name} definition",
        importance=importance,
        definition_chunk_id=None if definition_chunk is None else definition_chunk.id,
    )
    session.add(concept)
    await session.flush()
    await ConceptRepository(session).add_mentions(
        user.id,
        concept.id,
        [NewMention(c.id, c.source_id, f"quote {c.ordinal}") for c in chunks],
    )
    return concept


async def _card(session: AsyncSession, user: TestUser, concept: Concept, chunk: Chunk) -> Card:
    card = Card(
        user_id=user.id,
        concept_id=concept.id,
        source_id=chunk.source_id,
        chunk_id=chunk.id,
        type=CardType.RECALL,
        prompt="Q?",
        answer="A",
        evidence_quote="spacing",
        prompt_version="v1",
    )
    session.add(card)
    await session.flush()
    return card


async def _corrections(session: AsyncSession, user: TestUser) -> list[Correction]:
    rows = await session.execute(
        select(Correction)
        .where(Correction.user_id == user.id)
        .execution_options(populate_existing=True)
    )
    return list(rows.scalars())


# ------------------------------------------------------------------------------------- read
async def test_list_filter_sort_and_pagination(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    s1, s2 = await _source(db_session, user_a, "One"), await _source(db_session, user_a, "Two")
    c1, c2 = await _chunk(db_session, user_a, s1), await _chunk(db_session, user_a, s2)
    await _concept(db_session, user_a, "Alpha", importance=5, chunks=[c1])
    await _concept(db_session, user_a, "Beta", importance=4, chunks=[c1, c2])
    await _concept(db_session, user_a, "Gamma_x", importance=1)

    body = (await api_client.get(URL, headers=user_a.headers)).json()
    assert [i["name"] for i in body["items"]] == ["Alpha", "Beta", "Gamma_x"]
    beta = body["items"][1]
    assert beta["mastery"] == "not_started"
    assert beta["mention_count"] == 2
    assert beta["source_count"] == 2

    by_source = (await api_client.get(f"{URL}?source_id={s2.id}", headers=user_a.headers)).json()
    assert [i["name"] for i in by_source["items"]] == ["Beta"]
    # "_" is a literal in q, not a wildcard
    q = (await api_client.get(f"{URL}?q=a_x", headers=user_a.headers)).json()
    assert [i["name"] for i in q["items"]] == ["Gamma_x"]
    mastery = await api_client.get(f"{URL}?sort=mastery", headers=user_a.headers)
    assert mastery.status_code == 200

    page1 = (await api_client.get(f"{URL}?limit=2", headers=user_a.headers)).json()
    assert len(page1["items"]) == 2
    assert page1["next_cursor"]
    page2 = (
        await api_client.get(f"{URL}?limit=2&cursor={page1['next_cursor']}", headers=user_a.headers)
    ).json()
    assert [i["name"] for i in page2["items"]] == ["Gamma_x"]
    assert page2["next_cursor"] is None
    bad = await api_client.get(f"{URL}?cursor=zzz", headers=user_a.headers)
    assert bad.status_code == 422


async def test_detail_has_definition_chunk_and_mentions(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    source = await _source(db_session, user_a, "Podcast")
    chunk = await _chunk(db_session, user_a, source)
    concept = await _concept(db_session, user_a, "Alpha", chunks=[chunk], definition_chunk=chunk)
    body = (await api_client.get(f"{URL}/{concept.id}", headers=user_a.headers)).json()
    assert body["definition_chunk"] == {
        "source_id": str(source.id),
        "source_title": "Podcast",
        "chunk_id": str(chunk.id),
    }
    assert body["mentions"] == [
        {
            "source_id": str(source.id),
            "source_title": "Podcast",
            "chunk_id": str(chunk.id),
            "evidence_quote": "quote 0",
        }
    ]
    assert body["related"] == []
    assert body["cards"] == []
    assert body["status"] == "active"


async def test_detail_of_deleted_concept_is_404(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    concept = await _concept(db_session, user_a, "Alpha")
    concept.status = ConceptStatus.DELETED
    await db_session.flush()
    resp = await api_client.get(f"{URL}/{concept.id}", headers=user_a.headers)
    assert resp.status_code == 404


# ------------------------------------------------------------------------------------ patch
async def test_patch_logs_correction_and_sets_user_edited(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    concept = await _concept(db_session, user_a, "Alpha")
    resp = await api_client.patch(
        f"{URL}/{concept.id}",
        headers=user_a.headers,
        json={"name": "Alpha Prime", "definition": "My own words."},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert (body["name"], body["definition"], body["user_edited"]) == (
        "Alpha Prime",
        "My own words.",
        True,
    )
    (correction,) = await _corrections(db_session, user_a)
    assert (correction.entity_type, correction.entity_id, correction.action) == (
        "concept",
        concept.id,
        "edit",
    )
    assert correction.before == {"name": "Alpha", "definition": "Alpha definition"}
    assert correction.after == {"name": "Alpha Prime", "definition": "My own words."}


async def test_patch_name_clash_is_409_and_changes_nothing(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    await _concept(db_session, user_a, "Alpha")
    other = await _concept(db_session, user_a, "Beta")
    resp = await api_client.patch(
        f"{URL}/{other.id}", headers=user_a.headers, json={"name": "alpha"}
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "conflict"
    assert await _corrections(db_session, user_a) == []
    assert (await api_client.get(f"{URL}/{other.id}", headers=user_a.headers)).json()[
        "name"
    ] == "Beta"


async def test_patch_validation(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    concept = await _concept(db_session, user_a, "Alpha")
    for body in ({}, {"name": "  "}, {"definition": ""}, {"importance": 5}):
        resp = await api_client.patch(f"{URL}/{concept.id}", headers=user_a.headers, json=body)
        assert resp.status_code == 422, body


# ------------------------------------------------------------------------------------ merge
async def test_merge_moves_mentions_cards_and_edges(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    source = await _source(db_session, user_a)
    c0 = await _chunk(db_session, user_a, source, 0)
    c1 = await _chunk(db_session, user_a, source, 1)
    c2 = await _chunk(db_session, user_a, source, 2)
    src = await _concept(db_session, user_a, "Dup", chunks=[c0, c1])
    dst = await _concept(db_session, user_a, "Main", chunks=[c1, c2])  # c1 overlaps
    third = await _concept(db_session, user_a, "Third")
    card = await _card(db_session, user_a, src, c0)
    db_session.add_all(
        [
            ConceptEdge(
                user_id=user_a.id,
                from_concept_id=src.id,
                to_concept_id=third.id,
                relation=RelationType.RELATED_TO,
                origin=EdgeOrigin.LLM,
            ),
            ConceptEdge(  # would become a self-loop
                user_id=user_a.id,
                from_concept_id=src.id,
                to_concept_id=dst.id,
                relation=RelationType.RELATED_TO,
                origin=EdgeOrigin.LLM,
            ),
        ]
    )
    await db_session.flush()

    resp = await api_client.post(
        f"{URL}/{src.id}/merge", headers=user_a.headers, json={"into_id": str(dst.id)}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == str(dst.id)
    assert body["mention_count"] == 3

    src_id, card_id, dst_id, third_id = src.id, card.id, dst.id, third.id
    db_session.expire_all()
    assert (await db_session.get(Card, card_id)).concept_id == dst_id  # type: ignore[union-attr]
    merged = await db_session.get(Concept, src_id)
    assert merged is not None
    assert (merged.status, merged.merged_into_id) == (ConceptStatus.MERGED, dst_id)
    mentions = await db_session.scalar(
        select(func.count()).where(ConceptMention.concept_id == src_id)
    )
    assert mentions == 0
    edges = (await db_session.execute(select(ConceptEdge))).scalars().all()
    assert [(e.from_concept_id, e.to_concept_id) for e in edges] == [(dst_id, third_id)]
    (correction,) = await _corrections(db_session, user_a)
    assert (correction.entity_id, correction.action) == (src_id, "merge")
    # the merged concept is gone from the API
    assert (await api_client.get(f"{URL}/{src_id}", headers=user_a.headers)).status_code == 404


async def test_merge_into_itself_is_422(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    concept = await _concept(db_session, user_a, "Alpha")
    resp = await api_client.post(
        f"{URL}/{concept.id}/merge", headers=user_a.headers, json={"into_id": str(concept.id)}
    )
    assert resp.status_code == 422


async def test_merge_into_missing_target_is_404(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    concept = await _concept(db_session, user_a, "Alpha")
    resp = await api_client.post(
        f"{URL}/{concept.id}/merge", headers=user_a.headers, json={"into_id": str(uuid.uuid4())}
    )
    assert resp.status_code == 404


async def test_merge_into_another_users_concept_is_404_and_moves_nothing(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser, user_b: TestUser
) -> None:
    source = await _source(db_session, user_b)
    chunk = await _chunk(db_session, user_b, source)
    mine = await _concept(db_session, user_b, "Mine", chunks=[chunk])
    card = await _card(db_session, user_b, mine, chunk)
    theirs = await _concept(db_session, user_a, "Theirs")

    resp = await api_client.post(
        f"{URL}/{mine.id}/merge", headers=user_b.headers, json={"into_id": str(theirs.id)}
    )
    assert resp.status_code == 404
    mine_id, card_id, theirs_id = mine.id, card.id, theirs.id
    db_session.expire_all()
    assert (await db_session.get(Card, card_id)).concept_id == mine_id  # type: ignore[union-attr]
    assert (await db_session.get(Concept, mine_id)).status == ConceptStatus.ACTIVE  # type: ignore[union-attr]
    assert (
        await db_session.scalar(select(func.count()).where(ConceptMention.concept_id == theirs_id))
        == 0
    )
    assert await _corrections(db_session, user_b) == []


# ----------------------------------------------------------------------------------- delete
async def test_delete_is_soft_keeps_cards_and_logs(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    source = await _source(db_session, user_a)
    chunk = await _chunk(db_session, user_a, source)
    concept = await _concept(db_session, user_a, "Alpha", chunks=[chunk])
    card = await _card(db_session, user_a, concept, chunk)

    resp = await api_client.delete(f"{URL}/{concept.id}", headers=user_a.headers)
    assert resp.status_code == 204
    concept_id, card_id = concept.id, card.id
    db_session.expire_all()
    assert (await db_session.get(Concept, concept_id)).status == ConceptStatus.DELETED  # type: ignore[union-attr]
    kept = await db_session.get(Card, card_id)
    assert kept is not None
    assert kept.concept_id is None
    (correction,) = await _corrections(db_session, user_a)
    assert (correction.action, correction.after) == ("delete", None)
    again = await api_client.delete(f"{URL}/{concept_id}", headers=user_a.headers)
    assert again.status_code == 404
    listed = (await api_client.get(URL, headers=user_a.headers)).json()
    assert listed["items"] == []


# ------------------------------------------------------------------- repository-level ACs
async def test_ac3_3_rerun_cannot_overwrite_user_edited_definition(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    source = await _source(db_session, user_a)
    chunk = await _chunk(db_session, user_a, source)
    concept = await _concept(db_session, user_a, "Alpha", chunks=[chunk])
    repo = ConceptRepository(db_session)

    # not edited: the pipeline may replace it
    assert await repo.maybe_replace_definition(user_a.id, concept.id, "Pipeline v2", chunk.id)
    await api_client.patch(
        f"{URL}/{concept.id}", headers=user_a.headers, json={"definition": "Mine"}
    )
    # edited: a re-run must not overwrite it
    assert not await repo.maybe_replace_definition(user_a.id, concept.id, "Pipeline v3", chunk.id)
    fresh = await repo.get(user_a.id, concept.id)
    assert fresh is not None
    assert fresh.definition == "Mine"


async def test_maybe_replace_definition_is_user_scoped(
    db_session: AsyncSession, user_a: TestUser, user_b: TestUser
) -> None:
    concept = await _concept(db_session, user_a, "Alpha")
    repo = ConceptRepository(db_session)
    assert not await repo.maybe_replace_definition(user_b.id, concept.id, "Hijack", None)
    assert await repo.find_active_by_normalized(user_b.id, ["alpha"]) == {}
    assert await repo.get(user_b.id, concept.id) is None


async def test_nearest_active_cosine_and_active_only(
    db_session: AsyncSession, user_a: TestUser, user_b: TestUser
) -> None:
    repo = ConceptRepository(db_session)
    dims = 1536

    def vec(i: int) -> list[float]:
        v = [0.0] * dims
        v[i] = 1.0
        return v

    near = await repo.create(
        user_a.id, name="Near", normalized_name="near", definition="d",
        definition_chunk_id=None, importance=3, embedding=vec(0),
    )  # fmt: skip
    far = await repo.create(
        user_a.id, name="Far", normalized_name="far", definition="d",
        definition_chunk_id=None, importance=3, embedding=vec(1),
    )  # fmt: skip
    gone = await repo.create(
        user_a.id, name="Gone", normalized_name="gone", definition="d",
        definition_chunk_id=None, importance=3, embedding=vec(0),
    )  # fmt: skip
    await repo.create(
        user_b.id, name="Other", normalized_name="other", definition="d",
        definition_chunk_id=None, importance=3, embedding=vec(0),
    )  # fmt: skip
    await repo.soft_delete(user_a.id, gone.id)

    result = await repo.nearest_active(user_a.id, vec(0), limit=5)
    assert [c.id for c, _ in result] == [near.id, far.id]
    assert result[0][1] > 0.99
    assert result[1][1] < 0.01


async def test_add_mentions_is_idempotent_and_source_has_mentions(
    db_session: AsyncSession, user_a: TestUser
) -> None:
    source = await _source(db_session, user_a)
    chunk = await _chunk(db_session, user_a, source)
    concept = await _concept(db_session, user_a, "Alpha")
    repo = ConceptRepository(db_session)
    assert not await repo.source_has_mentions(user_a.id, source.id)
    m = [NewMention(chunk.id, source.id, "q")]
    assert await repo.add_mentions(user_a.id, concept.id, m) == 1
    assert await repo.add_mentions(user_a.id, concept.id, m) == 0
    assert await repo.source_has_mentions(user_a.id, source.id)
    assert [c.id for c in await SourceRepository(db_session).list_chunks(user_a.id, source.id)] == [
        chunk.id
    ]


async def test_ac3_4_deleting_a_source_removes_mentions_and_orphans_concepts(
    db_session: AsyncSession, user_a: TestUser
) -> None:
    s1, s2 = await _source(db_session, user_a, "One"), await _source(db_session, user_a, "Two")
    c1, c2 = await _chunk(db_session, user_a, s1), await _chunk(db_session, user_a, s2)
    shared = await _concept(db_session, user_a, "Shared", chunks=[c1, c2])
    orphan = await _concept(db_session, user_a, "Orphan", chunks=[c1])
    other = await _concept(db_session, user_a, "Untouched", chunks=[c2])

    ids = (shared.id, orphan.id, other.id)
    assert await SourceRepository(db_session).delete(user_a.id, s1.id)
    db_session.expire_all()
    shared_id, orphan_id, other_id = ids
    assert (await db_session.get(Concept, shared_id)).status == ConceptStatus.ACTIVE  # type: ignore[union-attr]
    assert (await db_session.get(Concept, other_id)).status == ConceptStatus.ACTIVE  # type: ignore[union-attr]
    assert (await db_session.get(Concept, orphan_id)).status == ConceptStatus.DELETED  # type: ignore[union-attr]
    remaining = (await db_session.execute(select(ConceptMention.concept_id))).scalars().all()
    assert sorted(remaining) == sorted([shared_id, other_id])
