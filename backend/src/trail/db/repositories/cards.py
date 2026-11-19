"""``app.cards``. Every method takes ``user_id`` and filters by it. Repositories never commit."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, update

from trail.db.models import Card, CardStatus, Concept, Source
from trail.db.repositories.base import UserScopedRepository


@dataclass(frozen=True, slots=True)
class CardView:
    card: Card
    source_title: str | None
    concept_name: str | None


def _view(row: Any) -> CardView:
    return CardView(card=row[0], source_title=row[1], concept_name=row[2])


class CardRepository(UserScopedRepository):
    def _joined(self, user_id: uuid.UUID) -> Any:
        return (
            select(Card, Source.title, Concept.name)
            .join(Source, (Source.id == Card.source_id) & (Source.user_id == user_id))
            .outerjoin(Concept, (Concept.id == Card.concept_id) & (Concept.user_id == user_id))
            .where(Card.user_id == user_id)
        )

    async def get(
        self, user_id: uuid.UUID, card_id: uuid.UUID, *, for_update: bool = False
    ) -> Card | None:
        """A non-deleted card owned by ``user_id`` (suspended included)."""
        stmt = select(Card).where(
            Card.user_id == user_id, Card.id == card_id, Card.status != CardStatus.DELETED
        )
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_view(self, user_id: uuid.UUID, card_id: uuid.UUID) -> CardView | None:
        stmt = self._joined(user_id).where(Card.id == card_id, Card.status != CardStatus.DELETED)
        row = (await self.session.execute(stmt.execution_options(populate_existing=True))).first()
        return _view(row) if row else None

    async def update(self, user_id: uuid.UUID, card_id: uuid.UUID, **values: Any) -> None:
        await self.session.execute(
            update(Card).where(Card.user_id == user_id, Card.id == card_id).values(**values)
        )
        await self.session.flush()

    # ----------------------------------------------------------------------------- queue
    def _queue_filters(
        self, stmt: Any, concept_id: uuid.UUID | None, source_id: uuid.UUID | None
    ) -> Any:
        if concept_id is not None:
            stmt = stmt.where(Card.concept_id == concept_id)
        if source_id is not None:
            stmt = stmt.where(Card.source_id == source_id)
        return stmt

    async def due_cards(
        self,
        user_id: uuid.UUID,
        now: dt.datetime,
        limit: int,
        concept_id: uuid.UUID | None = None,
        source_id: uuid.UUID | None = None,
    ) -> list[CardView]:
        stmt = self._joined(user_id).where(
            Card.status == CardStatus.ACTIVE, Card.is_new.is_(False), Card.due <= now
        )
        stmt = self._queue_filters(stmt, concept_id, source_id)
        stmt = stmt.order_by(Card.due, Card.id).limit(limit)
        return [_view(r) for r in (await self.session.execute(stmt)).all()]

    async def new_cards(
        self,
        user_id: uuid.UUID,
        limit: int,
        concept_id: uuid.UUID | None = None,
        source_id: uuid.UUID | None = None,
    ) -> list[CardView]:
        if limit <= 0:
            return []
        stmt = self._joined(user_id).where(Card.status == CardStatus.ACTIVE, Card.is_new.is_(True))
        stmt = self._queue_filters(stmt, concept_id, source_id)
        stmt = stmt.order_by(Card.created_at, Card.id).limit(limit)
        return [_view(r) for r in (await self.session.execute(stmt)).all()]

    async def count_due(self, user_id: uuid.UUID, now: dt.datetime) -> int:
        stmt = select(func.count()).where(
            Card.user_id == user_id,
            Card.status == CardStatus.ACTIVE,
            Card.is_new.is_(False),
            Card.due <= now,
        )
        return int(await self.session.scalar(stmt) or 0)

    async def count_new(self, user_id: uuid.UUID) -> int:
        stmt = select(func.count()).where(
            Card.user_id == user_id, Card.status == CardStatus.ACTIVE, Card.is_new.is_(True)
        )
        return int(await self.session.scalar(stmt) or 0)

    async def next_due(self, user_id: uuid.UUID) -> dt.datetime | None:
        stmt = select(func.min(Card.due)).where(
            Card.user_id == user_id, Card.status == CardStatus.ACTIVE, Card.is_new.is_(False)
        )
        return await self.session.scalar(stmt)

    # ---------------------------------------------------------------------------- concepts
    async def state_rows_for_concepts(
        self, user_id: uuid.UUID, concept_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, list[tuple[int, float | None, bool]]]:
        """``(fsrs_state, stability, is_new)`` of each concept's active cards."""
        out: dict[uuid.UUID, list[tuple[int, float | None, bool]]] = {}
        if not concept_ids:
            return out
        stmt = select(Card.concept_id, Card.fsrs_state, Card.stability, Card.is_new).where(
            Card.user_id == user_id,
            Card.status == CardStatus.ACTIVE,
            Card.concept_id.in_(list(concept_ids)),
        )
        for concept_id, state, stability, is_new in (await self.session.execute(stmt)).all():
            out.setdefault(concept_id, []).append((state, stability, is_new))
        return out

    async def for_concept(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> list[Card]:
        stmt = (
            select(Card)
            .where(
                Card.user_id == user_id,
                Card.concept_id == concept_id,
                Card.status == CardStatus.ACTIVE,
            )
            .order_by(Card.created_at, Card.id)
        )
        return list((await self.session.execute(stmt)).scalars())
