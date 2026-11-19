"""Test data: one row in every user-owned table for a user, plus row counting across all tables."""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from trail.db import models as m
from trail.db.models import USER_OWNED_MODELS, User

VECTOR = [0.0] * (m.EMBEDDING_DIM - 1) + [1.0]


@dataclass(frozen=True)
class SeededAccount:
    user_id: uuid.UUID
    ids: dict[str, uuid.UUID]  # table name -> a row id (or the user id for composite-key tables)


async def seed_full_account(session: AsyncSession, user_id: uuid.UUID) -> SeededAccount:
    """Insert one row into every table in ``USER_OWNED_MODELS`` for ``user_id``.

    The ``app.users`` row must already exist.
    """
    now = dt.datetime.now(dt.UTC)
    goal = m.Goal(user_id=user_id, title="Learn spaced repetition", embedding=VECTOR)
    source = m.Source(
        user_id=user_id,
        kind=m.SourceKind.TEXT_NOTE,
        title="Forgetting curve notes",
        raw_text="The forgetting curve describes memory decay.",
        content_hash=f"hash-{user_id}",
        char_count=44,
        status=m.SourceStatus.READY,
    )
    session.add_all([goal, source])
    await session.flush()

    chunk = m.Chunk(
        user_id=user_id,
        source_id=source.id,
        ordinal=0,
        text="The forgetting curve describes memory decay.",
        token_count=8,
        start_char=0,
        end_char=44,
        embedding=VECTOR,
    )
    session.add(chunk)
    await session.flush()

    concept_a = m.Concept(
        user_id=user_id,
        name="Forgetting curve",
        normalized_name="forgetting curve",
        definition="How memory decays over time.",
        definition_chunk_id=chunk.id,
        embedding=VECTOR,
    )
    concept_b = m.Concept(
        user_id=user_id,
        name="Memory decay",
        normalized_name="memory decay",
        definition="Loss of memory over time.",
        definition_chunk_id=chunk.id,
    )
    session.add_all([concept_a, concept_b])
    await session.flush()
    # Self-referencing FK (merged_into_id) must not block cascade deletion.
    concept_b.merged_into_id = concept_a.id

    card = m.Card(
        user_id=user_id,
        concept_id=concept_a.id,
        source_id=source.id,
        chunk_id=chunk.id,
        type=m.CardType.RECALL,
        prompt="What does the forgetting curve describe?",
        answer="Memory decay over time.",
        evidence_quote="describes memory decay",
        prompt_version="card_gen/v1",
    )
    thread = m.TutorThread(user_id=user_id, title="Questions")
    session.add_all([card, thread])
    await session.flush()

    edge = m.ConceptEdge(
        user_id=user_id,
        from_concept_id=concept_a.id,
        to_concept_id=concept_b.id,
        relation=m.RelationType.RELATED_TO,
        origin=m.EdgeOrigin.LLM,
        evidence_chunk_id=chunk.id,
    )
    mention = m.ConceptMention(
        concept_id=concept_a.id,
        chunk_id=chunk.id,
        source_id=source.id,
        user_id=user_id,
        evidence_quote="forgetting curve",
    )
    review = m.Review(user_id=user_id, card_id=card.id, rating=3, due_before=now, due_after=now)
    message = m.TutorMessage(
        thread_id=thread.id, user_id=user_id, role="user", content="What is decay?"
    )
    report = m.WeeklyReport(
        user_id=user_id, week_start=dt.date(2026, 11, 16), goal_id=goal.id, metrics={"reviews": 1}
    )
    job = m.Job(
        user_id=user_id,
        type="ingest_source",
        dedupe_key=f"ingest_source:{source.id}:v1",
        payload={"source_id": str(source.id)},
    )
    session.add_all([edge, mention, review, message, report, job])
    await session.flush()

    llm_call = m.LlmCall(
        user_id=user_id,
        job_id=job.id,
        purpose="concept_extract",
        provider="fake",
        model="fake-model",
        prompt_version="concept_extract/v1",
        cost_usd_est=Decimal("0.000123"),
        ok=True,
    )
    correction = m.Correction(
        user_id=user_id,
        entity_type="concept",
        entity_id=concept_a.id,
        action="rename",
        before={"name": "forgetting"},
        after={"name": "Forgetting curve"},
    )
    usage = m.UsageDaily(user_id=user_id, day=dt.date(2026, 11, 19), sources_created=1)
    session.add_all([llm_call, correction, usage])
    await session.flush()

    ids: dict[str, uuid.UUID] = {
        "goals": goal.id,
        "sources": source.id,
        "chunks": chunk.id,
        "concepts": concept_a.id,
        "concept_mentions": concept_a.id,
        "concept_edges": edge.id,
        "cards": card.id,
        "reviews": review.id,
        "tutor_threads": thread.id,
        "tutor_messages": message.id,
        "weekly_reports": report.id,
        "jobs": job.id,
        "llm_calls": llm_call.id,
        "corrections": correction.id,
        "usage_daily": user_id,
    }
    return SeededAccount(user_id=user_id, ids=ids)


async def count_rows_for_user(session: AsyncSession, user_id: uuid.UUID) -> dict[str, int]:
    """Row count per app table for ``user_id`` (``users`` counted by id)."""
    counts: dict[str, int] = {}
    user_table: Any = User.__table__
    counts["users"] = (
        await session.scalar(
            select(func.count()).select_from(user_table).where(user_table.c.id == user_id)
        )
        or 0
    )
    for model in USER_OWNED_MODELS:
        table: Any = model.__table__
        counts[table.name] = (
            await session.scalar(
                select(func.count()).select_from(table).where(table.c.user_id == user_id)
            )
            or 0
        )
    return counts
