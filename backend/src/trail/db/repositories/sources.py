"""``app.sources`` and ``app.chunks``. Every method takes ``user_id`` and filters by it."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from trail.db.models import (
    Card,
    CardStatus,
    Chunk,
    Concept,
    ConceptEdge,
    ConceptMention,
    ConceptStatus,
    EdgeOrigin,
    LlmCall,
    Source,
    SourceStatus,
    UsageDaily,
)
from trail.db.repositories.base import UserScopedRepository


@dataclass(frozen=True, slots=True)
class NewChunk:
    ordinal: int
    text: str
    token_count: int
    start_char: int
    end_char: int


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class SourceRepository(UserScopedRepository):
    # ------------------------------------------------------------------------------- sources
    async def get(self, user_id: uuid.UUID, source_id: uuid.UUID) -> Source | None:
        stmt = (
            select(Source)
            .where(Source.id == source_id, Source.user_id == user_id)
            .execution_options(populate_existing=True)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_hash(
        self, user_id: uuid.UUID, content_hash: str, *, exclude_id: uuid.UUID | None = None
    ) -> Source | None:
        stmt = select(Source).where(Source.user_id == user_id, Source.content_hash == content_hash)
        if exclude_id is not None:
            stmt = stmt.where(Source.id != exclude_id)
        return (await self.session.execute(stmt.limit(1))).scalar_one_or_none()

    async def create(self, user_id: uuid.UUID, **values: Any) -> Source:
        source = Source(user_id=user_id, **values)
        self.session.add(source)
        await self.session.flush()
        await self.session.refresh(source)
        return source

    async def update(
        self, user_id: uuid.UUID, source_id: uuid.UUID, **values: Any
    ) -> Source | None:
        result = await self.session.execute(
            update(Source)
            .where(Source.id == source_id, Source.user_id == user_id)
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        if getattr(result, "rowcount", 0) == 0:
            return None
        return await self.get(user_id, source_id)

    async def list(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        status: SourceStatus | None = None,
        q: str | None = None,
        after: tuple[dt.datetime, uuid.UUID] | None = None,
    ) -> Sequence[Source]:
        """Newest first; keyset pagination on ``(created_at, id)``."""
        stmt = select(Source).where(Source.user_id == user_id)
        if status is not None:
            stmt = stmt.where(Source.status == status)
        if q:
            stmt = stmt.where(Source.title.ilike(f"%{_escape_like(q)}%", escape="\\"))
        if after is not None:
            created_at, last_id = after
            stmt = stmt.where(
                or_(
                    Source.created_at < created_at,
                    and_(Source.created_at == created_at, Source.id < last_id),
                )
            )
        stmt = stmt.order_by(Source.created_at.desc(), Source.id.desc()).limit(limit)
        return (await self.session.execute(stmt)).scalars().all()

    async def delete(self, user_id: uuid.UUID, source_id: uuid.UUID) -> bool:
        """Delete with cascade and the ARCHITECTURE §4 clean-up. Returns False if not found.

        Concepts left with zero mentions become ``deleted``; ``llm`` edges whose evidence chunk
        was in this source are deleted.
        """
        if await self.get(user_id, source_id) is None:
            return False
        chunk_ids = select(Chunk.id).where(Chunk.user_id == user_id, Chunk.source_id == source_id)
        concept_ids = list(
            (
                await self.session.execute(
                    select(ConceptMention.concept_id)
                    .where(ConceptMention.user_id == user_id, ConceptMention.source_id == source_id)
                    .distinct()
                )
            ).scalars()
        )
        await self.session.execute(
            delete(ConceptEdge).where(
                ConceptEdge.user_id == user_id,
                ConceptEdge.origin == EdgeOrigin.LLM,
                ConceptEdge.evidence_chunk_id.in_(chunk_ids),
            )
        )
        await self.session.execute(
            delete(Source).where(Source.id == source_id, Source.user_id == user_id)
        )
        if concept_ids:
            still_mentioned = select(ConceptMention.concept_id).where(
                ConceptMention.user_id == user_id, ConceptMention.concept_id == Concept.id
            )
            await self.session.execute(
                update(Concept)
                .where(
                    Concept.user_id == user_id,
                    Concept.id.in_(concept_ids),
                    Concept.status == ConceptStatus.ACTIVE,
                    ~still_mentioned.exists(),
                )
                .values(status=ConceptStatus.DELETED, updated_at=func.now())
                .execution_options(synchronize_session=False)
            )
        return True

    async def counts(self, user_id: uuid.UUID, source_id: uuid.UUID) -> tuple[int, int]:
        """(concepts mentioned in the source, non-deleted cards from the source)."""
        concepts = await self.session.scalar(
            select(func.count(func.distinct(ConceptMention.concept_id))).where(
                ConceptMention.user_id == user_id, ConceptMention.source_id == source_id
            )
        )
        cards = await self.session.scalar(
            select(func.count()).where(
                Card.user_id == user_id,
                Card.source_id == source_id,
                Card.status != CardStatus.DELETED,
            )
        )
        return int(concepts or 0), int(cards or 0)

    # -------------------------------------------------------------------------------- chunks
    async def get_chunk(
        self, user_id: uuid.UUID, source_id: uuid.UUID, chunk_id: uuid.UUID
    ) -> Chunk | None:
        stmt = select(Chunk).where(
            Chunk.id == chunk_id, Chunk.source_id == source_id, Chunk.user_id == user_id
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_chunks(self, user_id: uuid.UUID, source_id: uuid.UUID) -> list[Chunk]:
        stmt = (
            select(Chunk)
            .where(Chunk.user_id == user_id, Chunk.source_id == source_id)
            .order_by(Chunk.ordinal)
        )
        return list((await self.session.execute(stmt)).scalars())

    async def count_chunks(self, user_id: uuid.UUID, source_id: uuid.UUID) -> int:
        value = await self.session.scalar(
            select(func.count()).where(Chunk.user_id == user_id, Chunk.source_id == source_id)
        )
        return int(value or 0)

    async def replace_chunks(
        self, user_id: uuid.UUID, source_id: uuid.UUID, chunks: Sequence[NewChunk]
    ) -> None:
        """Delete then insert, in the caller's transaction (the caller commits once)."""
        await self.session.execute(
            delete(Chunk).where(Chunk.user_id == user_id, Chunk.source_id == source_id)
        )
        self.session.add_all(
            [
                Chunk(
                    user_id=user_id,
                    source_id=source_id,
                    ordinal=c.ordinal,
                    text=c.text,
                    token_count=c.token_count,
                    start_char=c.start_char,
                    end_char=c.end_char,
                )
                for c in chunks
            ]
        )
        await self.session.flush()

    async def chunks_missing_embedding(
        self, user_id: uuid.UUID, source_id: uuid.UUID
    ) -> list[tuple[uuid.UUID, str]]:
        rows = await self.session.execute(
            select(Chunk.id, Chunk.text)
            .where(
                Chunk.user_id == user_id,
                Chunk.source_id == source_id,
                Chunk.embedding.is_(None),
            )
            .order_by(Chunk.ordinal)
        )
        return [(row.id, row.text) for row in rows]

    async def set_embeddings(
        self, user_id: uuid.UUID, source_id: uuid.UUID, vectors: dict[uuid.UUID, list[float]]
    ) -> int:
        """Set embeddings only where still NULL (idempotent). Returns rows updated."""
        updated = 0
        for chunk_id, vector in vectors.items():
            result = await self.session.execute(
                update(Chunk)
                .where(
                    Chunk.id == chunk_id,
                    Chunk.user_id == user_id,
                    Chunk.source_id == source_id,
                    Chunk.embedding.is_(None),
                )
                .values(embedding=vector)
                .execution_options(synchronize_session=False)
            )
            updated += int(getattr(result, "rowcount", 0) or 0)
        return updated


class UsageRepository(UserScopedRepository):
    async def increment_sources(self, user_id: uuid.UUID, day: dt.date) -> int:
        """Atomically count one more source for ``day``; returns the new total."""
        stmt = insert(UsageDaily).values(user_id=user_id, day=day, sources_created=1)
        stmt = stmt.on_conflict_do_update(
            index_elements=[UsageDaily.user_id, UsageDaily.day],
            set_={"sources_created": UsageDaily.sources_created + 1},
        ).returning(UsageDaily.sources_created)
        return int((await self.session.execute(stmt)).scalar_one())

    async def increment_tutor_questions(self, user_id: uuid.UUID, day: dt.date) -> int:
        """Atomically count one more tutor question for ``day``; returns the new total."""
        stmt = insert(UsageDaily).values(user_id=user_id, day=day, tutor_questions=1)
        stmt = stmt.on_conflict_do_update(
            index_elements=[UsageDaily.user_id, UsageDaily.day],
            set_={"tutor_questions": UsageDaily.tutor_questions + 1},
        ).returning(UsageDaily.tutor_questions)
        return int((await self.session.execute(stmt)).scalar_one())

    async def llm_spend_since(self, since: dt.datetime) -> float:
        """Sum of estimated LLM cost (USD) for calls at or after ``since`` (all users)."""
        # A row with tokens but no cost (an unpriced model id) counts at a conservative price,
        # so the budget cannot be bypassed.
        fallback = (
            func.coalesce(LlmCall.input_tokens, 0) * 2
            + func.coalesce(LlmCall.output_tokens, 0) * 10
        ) / 1_000_000
        stmt = select(
            func.coalesce(func.sum(func.coalesce(LlmCall.cost_usd_est, fallback)), 0)
        ).where(LlmCall.created_at >= since)
        return float((await self.session.execute(stmt)).scalar_one())

    async def decrement_tutor_questions(self, user_id: uuid.UUID, day: dt.date) -> None:
        """Give back one tutor question for ``day`` (never below zero)."""
        await self.session.execute(
            update(UsageDaily)
            .where(UsageDaily.user_id == user_id, UsageDaily.day == day)
            .values(tutor_questions=func.greatest(UsageDaily.tutor_questions - 1, 0))
        )
