"""``app.concepts``, ``app.concept_mentions`` and edges. Every method takes ``user_id`` and
filters by it. Repositories never commit."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert

from trail.db.models import (
    Card,
    Chunk,
    Concept,
    ConceptEdge,
    ConceptMention,
    ConceptStatus,
    Source,
)
from trail.db.repositories.base import UserScopedRepository


@dataclass(frozen=True, slots=True)
class NewMention:
    chunk_id: uuid.UUID
    source_id: uuid.UUID
    evidence_quote: str


@dataclass(frozen=True, slots=True)
class ConceptCounts:
    source_count: int
    mention_count: int


@dataclass(frozen=True, slots=True)
class MentionRow:
    source_id: uuid.UUID
    source_title: str | None
    chunk_id: uuid.UUID
    evidence_quote: str


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class ConceptRepository(UserScopedRepository):
    # ------------------------------------------------------------------ pipeline helpers
    async def find_active_by_normalized(
        self, user_id: uuid.UUID, names: Iterable[str]
    ) -> dict[str, Concept]:
        wanted = list(set(names))
        if not wanted:
            return {}
        stmt = (
            select(Concept)
            .where(
                Concept.user_id == user_id,
                Concept.status == ConceptStatus.ACTIVE,
                Concept.normalized_name.in_(wanted),
            )
            .execution_options(populate_existing=True)
        )
        return {c.normalized_name: c for c in (await self.session.execute(stmt)).scalars()}

    async def nearest_active(
        self, user_id: uuid.UUID, embedding: Sequence[float], limit: int = 5
    ) -> list[tuple[Concept, float]]:
        """Active concepts nearest by cosine similarity (1 - cosine distance), best first."""
        distance = Concept.embedding.cosine_distance(list(embedding))
        stmt = (
            select(Concept, (1 - distance).label("similarity"))
            .where(
                Concept.user_id == user_id,
                Concept.status == ConceptStatus.ACTIVE,
                Concept.embedding.is_not(None),
            )
            .order_by(distance)
            .limit(limit)
        )
        rows = await self.session.execute(stmt)
        return [(row[0], float(row[1])) for row in rows]

    async def create(
        self,
        user_id: uuid.UUID,
        *,
        name: str,
        normalized_name: str,
        definition: str,
        definition_chunk_id: uuid.UUID | None,
        importance: int,
        embedding: Sequence[float] | None,
    ) -> Concept:
        concept = Concept(
            user_id=user_id,
            name=name,
            normalized_name=normalized_name,
            definition=definition,
            definition_chunk_id=definition_chunk_id,
            importance=importance,
            embedding=None if embedding is None else list(embedding),
        )
        self.session.add(concept)
        await self.session.flush()
        await self.session.refresh(concept)
        return concept

    async def add_mentions(
        self, user_id: uuid.UUID, concept_id: uuid.UUID, mentions: Sequence[NewMention]
    ) -> int:
        """Insert mentions, ignoring ones that already exist (idempotent). Returns rows added."""
        if not mentions:
            return 0
        owned = await self.session.scalar(
            select(func.count()).where(Concept.id == concept_id, Concept.user_id == user_id)
        )
        if not owned:
            return 0
        stmt = (
            insert(ConceptMention)
            .values(
                [
                    {
                        "concept_id": concept_id,
                        "chunk_id": m.chunk_id,
                        "source_id": m.source_id,
                        "user_id": user_id,
                        "evidence_quote": m.evidence_quote,
                    }
                    for m in mentions
                ]
            )
            .on_conflict_do_nothing(index_elements=["concept_id", "chunk_id"])
        )
        result = await self.session.execute(stmt)
        return int(getattr(result, "rowcount", 0) or 0)

    async def maybe_replace_definition(
        self,
        user_id: uuid.UUID,
        concept_id: uuid.UUID,
        definition: str,
        chunk_id: uuid.UUID | None,
    ) -> bool:
        """Replace the definition unless the user edited it (AC3.3, enforced in SQL)."""
        result = await self.session.execute(
            update(Concept)
            .where(
                Concept.id == concept_id,
                Concept.user_id == user_id,
                Concept.user_edited.is_(False),
            )
            .values(definition=definition, definition_chunk_id=chunk_id, updated_at=func.now())
            .execution_options(synchronize_session=False)
        )
        return bool(getattr(result, "rowcount", 0))

    async def source_has_mentions(self, user_id: uuid.UUID, source_id: uuid.UUID) -> bool:
        found = await self.session.scalar(
            select(ConceptMention.concept_id)
            .where(ConceptMention.user_id == user_id, ConceptMention.source_id == source_id)
            .limit(1)
        )
        return found is not None

    # --------------------------------------------------------------------------- reads
    async def get(
        self, user_id: uuid.UUID, concept_id: uuid.UUID, *, active_only: bool = True
    ) -> Concept | None:
        stmt = (
            select(Concept)
            .where(Concept.id == concept_id, Concept.user_id == user_id)
            .execution_options(populate_existing=True)
        )
        if active_only:
            stmt = stmt.where(Concept.status == ConceptStatus.ACTIVE)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        offset: int = 0,
        source_id: uuid.UUID | None = None,
        q: str | None = None,
        sort: str = "importance",
    ) -> list[tuple[Concept, ConceptCounts]]:
        mentions = (
            select(
                ConceptMention.concept_id.label("concept_id"),
                func.count(func.distinct(ConceptMention.source_id)).label("source_count"),
                func.count().label("mention_count"),
            )
            .where(ConceptMention.user_id == user_id)
            .group_by(ConceptMention.concept_id)
            .subquery()
        )
        stmt = (
            select(
                Concept,
                func.coalesce(mentions.c.source_count, 0),
                func.coalesce(mentions.c.mention_count, 0),
            )
            .outerjoin(mentions, mentions.c.concept_id == Concept.id)
            .where(Concept.user_id == user_id, Concept.status == ConceptStatus.ACTIVE)
        )
        if source_id is not None:
            in_source = select(ConceptMention.concept_id).where(
                ConceptMention.user_id == user_id, ConceptMention.source_id == source_id
            )
            stmt = stmt.where(Concept.id.in_(in_source))
        if q:
            stmt = stmt.where(Concept.name.ilike(f"%{_escape_like(q)}%", escape="\\"))
        if sort == "recent":
            stmt = stmt.order_by(Concept.created_at.desc(), Concept.id)
        else:
            stmt = stmt.order_by(Concept.importance.desc(), Concept.name, Concept.id)
        stmt = stmt.offset(offset).limit(limit).execution_options(populate_existing=True)
        rows = await self.session.execute(stmt)
        return [(r[0], ConceptCounts(int(r[1]), int(r[2]))) for r in rows]

    async def counts(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> ConceptCounts:
        row = (
            await self.session.execute(
                select(
                    func.count(func.distinct(ConceptMention.source_id)),
                    func.count(),
                ).where(ConceptMention.user_id == user_id, ConceptMention.concept_id == concept_id)
            )
        ).one()
        return ConceptCounts(int(row[0]), int(row[1]))

    async def mention_rows(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> list[MentionRow]:
        stmt = (
            select(
                ConceptMention.source_id,
                Source.title,
                ConceptMention.chunk_id,
                ConceptMention.evidence_quote,
            )
            .join(Source, Source.id == ConceptMention.source_id)
            .join(Chunk, Chunk.id == ConceptMention.chunk_id)
            .where(
                ConceptMention.user_id == user_id,
                ConceptMention.concept_id == concept_id,
                Source.user_id == user_id,
            )
            .order_by(Source.created_at, Chunk.ordinal)
        )
        return [MentionRow(r[0], r[1], r[2], r[3]) for r in await self.session.execute(stmt)]

    async def definition_chunk_source(
        self, user_id: uuid.UUID, chunk_id: uuid.UUID
    ) -> tuple[uuid.UUID, str | None] | None:
        row = (
            await self.session.execute(
                select(Chunk.source_id, Source.title)
                .join(Source, Source.id == Chunk.source_id)
                .where(Chunk.id == chunk_id, Chunk.user_id == user_id)
            )
        ).one_or_none()
        return None if row is None else (row[0], row[1])

    # --------------------------------------------------------------------------- writes
    async def update_fields(
        self, user_id: uuid.UUID, concept_id: uuid.UUID, **values: Any
    ) -> Concept | None:
        result = await self.session.execute(
            update(Concept)
            .where(
                Concept.id == concept_id,
                Concept.user_id == user_id,
                Concept.status == ConceptStatus.ACTIVE,
            )
            .values(**values, updated_at=func.now())
            .execution_options(synchronize_session=False)
        )
        if not getattr(result, "rowcount", 0):
            return None
        return await self.get(user_id, concept_id)

    async def merge(self, user_id: uuid.UUID, from_id: uuid.UUID, into_id: uuid.UUID) -> None:
        """Move mentions, cards and edges from ``from_id`` to ``into_id``; mark it merged.

        Both concepts must already be verified as the caller's active concepts.
        """
        old = ConceptMention
        moved = select(
            literal(into_id, old.concept_id.type),
            old.chunk_id,
            old.source_id,
            old.user_id,
            old.evidence_quote,
        ).where(old.user_id == user_id, old.concept_id == from_id)
        await self.session.execute(
            insert(ConceptMention)
            .from_select(
                ["concept_id", "chunk_id", "source_id", "user_id", "evidence_quote"], moved
            )
            .on_conflict_do_nothing(index_elements=["concept_id", "chunk_id"])
        )
        await self.session.execute(
            delete(ConceptMention).where(
                ConceptMention.user_id == user_id, ConceptMention.concept_id == from_id
            )
        )
        await self.session.execute(
            update(Card)
            .where(Card.user_id == user_id, Card.concept_id == from_id)
            .values(concept_id=into_id)
            .execution_options(synchronize_session=False)
        )
        edges = (
            (
                await self.session.execute(
                    select(ConceptEdge).where(
                        ConceptEdge.user_id == user_id,
                        (ConceptEdge.from_concept_id == from_id)
                        | (ConceptEdge.to_concept_id == from_id),
                    )
                )
            )
            .scalars()
            .all()
        )
        for edge in edges:
            new_from = into_id if edge.from_concept_id == from_id else edge.from_concept_id
            new_to = into_id if edge.to_concept_id == from_id else edge.to_concept_id
            if new_from != new_to:  # drop self-loops
                await self.session.execute(
                    insert(ConceptEdge)
                    .values(
                        user_id=user_id,
                        from_concept_id=new_from,
                        to_concept_id=new_to,
                        relation=edge.relation,
                        origin=edge.origin,
                        weight=edge.weight,
                        evidence_chunk_id=edge.evidence_chunk_id,
                    )
                    .on_conflict_do_nothing(
                        index_elements=["user_id", "from_concept_id", "to_concept_id", "relation"]
                    )
                )
            await self.session.execute(
                delete(ConceptEdge).where(ConceptEdge.id == edge.id, ConceptEdge.user_id == user_id)
            )
        await self.session.execute(
            update(Concept)
            .where(Concept.id == from_id, Concept.user_id == user_id)
            .values(status=ConceptStatus.MERGED, merged_into_id=into_id, updated_at=func.now())
            .execution_options(synchronize_session=False)
        )

    async def soft_delete(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> bool:
        result = await self.session.execute(
            update(Concept)
            .where(
                Concept.id == concept_id,
                Concept.user_id == user_id,
                Concept.status == ConceptStatus.ACTIVE,
            )
            .values(status=ConceptStatus.DELETED, updated_at=func.now())
            .execution_options(synchronize_session=False)
        )
        if not getattr(result, "rowcount", 0):
            return False
        await self.session.execute(
            update(Card)
            .where(Card.user_id == user_id, Card.concept_id == concept_id)
            .values(concept_id=None)
            .execution_options(synchronize_session=False)
        )
        await self.session.execute(
            delete(ConceptEdge).where(
                ConceptEdge.user_id == user_id,
                (ConceptEdge.from_concept_id == concept_id)
                | (ConceptEdge.to_concept_id == concept_id),
            )
        )
        return True
