"""Queries the card-generation pipeline step needs (AI_SPEC §5). Every method takes ``user_id`` and
filters by it. Never commits. (The review/browse card repository is a separate module.)"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import func, select

from trail.db.models import (
    Card,
    CardStatus,
    CardType,
    Chunk,
    Concept,
    ConceptMention,
    ConceptStatus,
)
from trail.db.repositories.base import UserScopedRepository


@dataclass(slots=True)
class ConceptGroup:
    concept_id: uuid.UUID
    name: str
    definition: str
    importance: int
    chunks: list[tuple[uuid.UUID, str]] = field(default_factory=list)  # (chunk_id, text)


@dataclass(frozen=True, slots=True)
class NewCard:
    concept_id: uuid.UUID
    chunk_id: uuid.UUID
    prompt: str
    answer: str
    explanation: str | None
    evidence_quote: str
    prompt_version: str


class CardPipelineRepository(UserScopedRepository):
    async def source_has_cards(self, user_id: uuid.UUID, source_id: uuid.UUID) -> bool:
        found = await self.session.scalar(
            select(Card.id).where(Card.user_id == user_id, Card.source_id == source_id).limit(1)
        )
        return found is not None

    async def concept_groups(
        self,
        user_id: uuid.UUID,
        source_id: uuid.UUID,
        *,
        max_concepts: int = 12,
        max_chunks: int = 3,
    ) -> list[ConceptGroup]:
        """Active concepts mentioned in the source, most important first, each with the source's
        mention chunks (in reading order, at most ``max_chunks``)."""
        concept_rows = (
            await self.session.execute(
                select(Concept)
                .where(
                    Concept.user_id == user_id,
                    Concept.status == ConceptStatus.ACTIVE,
                    Concept.id.in_(
                        select(ConceptMention.concept_id).where(
                            ConceptMention.user_id == user_id,
                            ConceptMention.source_id == source_id,
                        )
                    ),
                )
                .order_by(Concept.importance.desc(), Concept.name, Concept.id)
                .limit(max_concepts)
                .execution_options(populate_existing=True)
            )
        ).scalars()
        groups = {
            c.id: ConceptGroup(c.id, c.name, c.definition, c.importance) for c in concept_rows
        }
        if not groups:
            return []
        mention_rows = await self.session.execute(
            select(ConceptMention.concept_id, Chunk.id, Chunk.text)
            .join(Chunk, Chunk.id == ConceptMention.chunk_id)
            .where(
                ConceptMention.user_id == user_id,
                ConceptMention.source_id == source_id,
                ConceptMention.concept_id.in_(list(groups)),
                Chunk.user_id == user_id,
            )
            .order_by(Chunk.ordinal)
        )
        for concept_id, chunk_id, text in mention_rows:
            group = groups[concept_id]
            if len(group.chunks) < max_chunks:
                group.chunks.append((chunk_id, text))
        return [g for g in groups.values() if g.chunks]

    async def existing_prompts(self, user_id: uuid.UUID) -> dict[uuid.UUID | None, list[str]]:
        """Prompts of the user's active cards, grouped by concept id (``None`` = no concept)."""
        rows = await self.session.execute(
            select(Card.concept_id, Card.prompt).where(
                Card.user_id == user_id, Card.status == CardStatus.ACTIVE
            )
        )
        out: dict[uuid.UUID | None, list[str]] = defaultdict(list)
        for concept_id, prompt in rows:
            out[concept_id].append(prompt)
        return dict(out)

    async def insert_cards(
        self, user_id: uuid.UUID, source_id: uuid.UUID, cards: list[NewCard]
    ) -> int:
        """Insert recall cards in the initial FSRS state (new, due now, no stability yet)."""
        for c in cards:
            self.session.add(
                Card(
                    user_id=user_id,
                    concept_id=c.concept_id,
                    source_id=source_id,
                    chunk_id=c.chunk_id,
                    type=CardType.RECALL,
                    prompt=c.prompt,
                    answer=c.answer,
                    explanation=c.explanation,
                    evidence_quote=c.evidence_quote,
                    prompt_version=c.prompt_version,
                    is_new=True,
                    due=func.now(),
                )
            )
        await self.session.flush()
        return len(cards)
