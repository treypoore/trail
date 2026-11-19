"""Concepts service: list, detail, edit, merge, delete. Every query is scoped to ``user_id``.

Edits and merges are human corrections: they are logged to ``app.corrections`` (CLAUDE rule 5).
"""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from trail.ai.guards import normalize_concept_name
from trail.api.schemas.concepts import (
    ConceptCard,
    ConceptDetail,
    ConceptPatch,
    ConceptSummary,
    DefinitionChunk,
    MentionOut,
)
from trail.db.models import Concept
from trail.db.repositories.cards import CardRepository
from trail.db.repositories.concepts import ConceptCounts, ConceptRepository
from trail.db.repositories.corrections import CorrectionRepository
from trail.errors import AppError, NotFoundError
from trail.srs.mastery import Mastery, card_state_label, compute_mastery

CONCEPT_NOT_FOUND = "Concept not found"


normalize_name = normalize_concept_name  # one normalizer for pipeline and edits (AI_SPEC §4)


def _summary(concept: Concept, counts: ConceptCounts, mastery: Mastery) -> ConceptSummary:
    return ConceptSummary(
        id=concept.id,
        name=concept.name,
        definition=concept.definition,
        importance=concept.importance,
        mastery=mastery,
        source_count=counts.source_count,
        mention_count=counts.mention_count,
        user_edited=concept.user_edited,
    )


def _snapshot(concept: Concept) -> dict[str, Any]:
    return {"name": concept.name, "definition": concept.definition}


def _encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(json.dumps([offset]).encode()).decode().rstrip("=")


def _decode_cursor(cursor: str) -> int:
    try:
        (offset,) = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        if not isinstance(offset, int) or offset < 0:
            raise ValueError
        return offset
    except (ValueError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise AppError("validation_error", "cursor: invalid", 422) from exc


async def _require(session: AsyncSession, user_id: uuid.UUID, concept_id: uuid.UUID) -> Concept:
    concept = await ConceptRepository(session).get(user_id, concept_id)
    if concept is None:
        raise NotFoundError(CONCEPT_NOT_FOUND)
    return concept


async def list_concepts(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    limit: int,
    source_id: uuid.UUID | None,
    q: str | None,
    sort: str,
    cursor: str | None,
) -> tuple[list[ConceptSummary], str | None]:
    offset = _decode_cursor(cursor) if cursor else 0
    rows = await ConceptRepository(session).list(
        user_id,
        limit=limit + 1,
        offset=offset,
        source_id=source_id,
        q=(q or "").strip() or None,
        sort="recent" if sort == "recent" else "importance",  # mastery: importance for now
    )
    page = rows[:limit]
    states = await CardRepository(session).state_rows_for_concepts(user_id, [c.id for c, _ in page])
    items = [_summary(c, n, compute_mastery(states.get(c.id, []))) for c, n in page]
    next_cursor = _encode_cursor(offset + limit) if len(rows) > limit else None
    return items, next_cursor


async def _detail(session: AsyncSession, user_id: uuid.UUID, concept: Concept) -> ConceptDetail:
    repo = ConceptRepository(session)
    counts = await repo.counts(user_id, concept.id)
    mentions = await repo.mention_rows(user_id, concept.id)
    definition_chunk = None
    if concept.definition_chunk_id is not None:
        found = await repo.definition_chunk_source(user_id, concept.definition_chunk_id)
        if found is not None:
            definition_chunk = DefinitionChunk(
                source_id=found[0], source_title=found[1], chunk_id=concept.definition_chunk_id
            )
    card_repo = CardRepository(session)
    states = await card_repo.state_rows_for_concepts(user_id, [concept.id])
    concept_cards = await card_repo.for_concept(user_id, concept.id)
    return ConceptDetail(
        **_summary(concept, counts, compute_mastery(states.get(concept.id, []))).model_dump(),
        definition_chunk=definition_chunk,
        mentions=[
            MentionOut(
                source_id=m.source_id,
                source_title=m.source_title,
                chunk_id=m.chunk_id,
                evidence_quote=m.evidence_quote,
            )
            for m in mentions
        ],
        related=[],
        cards=[
            ConceptCard(
                id=c.id, front=c.prompt, due=c.due, state=card_state_label(c.fsrs_state, c.is_new)
            )
            for c in concept_cards
        ],
        status=concept.status,
    )


async def get_concept(
    session: AsyncSession, user_id: uuid.UUID, concept_id: uuid.UUID
) -> ConceptDetail:
    return await _detail(session, user_id, await _require(session, user_id, concept_id))


async def patch_concept(
    session: AsyncSession, user_id: uuid.UUID, concept_id: uuid.UUID, body: ConceptPatch
) -> ConceptDetail:
    repo = ConceptRepository(session)
    concept = await _require(session, user_id, concept_id)
    before = _snapshot(concept)
    values: dict[str, Any] = {"user_edited": True}
    if body.name is not None:
        normalized = normalize_name(body.name)
        if not normalized:
            raise AppError("validation_error", "name: has no readable content", 422)
        if normalized != concept.normalized_name:
            clash = (await repo.find_active_by_normalized(user_id, [normalized])).get(normalized)
            if clash is not None and clash.id != concept.id:
                raise AppError("conflict", "Another concept already has that name", 409)
        values.update(name=body.name, normalized_name=normalized)
    if body.definition is not None:
        values["definition"] = body.definition
    try:
        updated = await repo.update_fields(user_id, concept_id, **values)
        if updated is None:
            raise NotFoundError(CONCEPT_NOT_FOUND)
        await CorrectionRepository(session).log(
            user_id, "concept", concept_id, "edit", before, _snapshot(updated)
        )
        await session.commit()
    except IntegrityError as exc:  # lost a race on the unique active name
        await session.rollback()
        raise AppError("conflict", "Another concept already has that name", 409) from exc
    return await get_concept(session, user_id, concept_id)


async def merge_concept(
    session: AsyncSession, user_id: uuid.UUID, concept_id: uuid.UUID, into_id: uuid.UUID
) -> ConceptDetail:
    if into_id == concept_id:
        raise AppError("validation_error", "into_id: cannot merge a concept into itself", 422)
    source = await _require(session, user_id, concept_id)
    target = await _require(session, user_id, into_id)  # foreign or missing -> 404
    repo = ConceptRepository(session)
    await repo.merge(user_id, source.id, target.id)
    await CorrectionRepository(session).log(
        user_id,
        "concept",
        source.id,
        "merge",
        {"name": source.name, "definition": source.definition},
        {"into_id": str(target.id), "into_name": target.name},
    )
    await session.commit()
    return await get_concept(session, user_id, into_id)


async def delete_concept(session: AsyncSession, user_id: uuid.UUID, concept_id: uuid.UUID) -> None:
    concept = await _require(session, user_id, concept_id)
    before = _snapshot(concept)
    if not await ConceptRepository(session).soft_delete(user_id, concept_id):
        raise NotFoundError(CONCEPT_NOT_FOUND)
    await CorrectionRepository(session).log(user_id, "concept", concept_id, "delete", before, None)
    await session.commit()
