"""``app.tutor_threads`` and ``app.tutor_messages``; every method filters by ``user_id``."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select, update

from trail.db.models import Concept, ConceptStatus, Source, TutorMessage, TutorThread
from trail.db.repositories.base import UserScopedRepository


class TutorRepository(UserScopedRepository):
    async def scope_target_exists(
        self, user_id: uuid.UUID, scope_type: str, target_id: uuid.UUID
    ) -> bool:
        """True when the user owns the (live) source or active concept a scope points at."""
        if scope_type == "source":
            stmt = select(Source.id).where(Source.id == target_id, Source.user_id == user_id)
        else:
            stmt = select(Concept.id).where(
                Concept.id == target_id,
                Concept.user_id == user_id,
                Concept.status == ConceptStatus.ACTIVE,
            )
        return (await self.session.execute(stmt)).first() is not None

    async def create_thread(self, user_id: uuid.UUID, scope: dict[str, Any]) -> TutorThread:
        thread = TutorThread(user_id=user_id, scope=scope, created_at=func.clock_timestamp())
        self.session.add(thread)
        await self.session.flush()
        await self.session.refresh(thread)
        return thread

    async def list_threads(self, user_id: uuid.UUID, *, limit: int = 100) -> Sequence[TutorThread]:
        stmt = (
            select(TutorThread)
            .where(TutorThread.user_id == user_id)
            .order_by(TutorThread.created_at.desc(), TutorThread.id.desc())
            .limit(limit)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def get_thread(self, user_id: uuid.UUID, thread_id: uuid.UUID) -> TutorThread | None:
        stmt = select(TutorThread).where(
            TutorThread.id == thread_id, TutorThread.user_id == user_id
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_messages(
        self, user_id: uuid.UUID, thread_id: uuid.UUID
    ) -> Sequence[TutorMessage]:
        stmt = (
            select(TutorMessage)
            .where(TutorMessage.user_id == user_id, TutorMessage.thread_id == thread_id)
            .order_by(TutorMessage.created_at, TutorMessage.role.desc())
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def add_message(
        self,
        user_id: uuid.UUID,
        thread_id: uuid.UUID,
        role: str,
        content: str,
        *,
        segments: list[dict[str, Any]] | None = None,
        grounded: bool | None = None,
        partial: bool | None = None,
        retrieved: list[dict[str, Any]] | None = None,
    ) -> TutorMessage:
        """Insert a message; the thread must be the user's (callers check, this enforces)."""
        thread = await self.get_thread(user_id, thread_id)
        if thread is None:
            raise LookupError("thread not found for user")
        message = TutorMessage(
            user_id=user_id,
            thread_id=thread_id,
            role=role,
            content=content,
            segments=segments,
            grounded=grounded,
            partial=partial,
            retrieved=retrieved,
            # now() is the transaction start; clock_timestamp() keeps user < assistant ordering.
            created_at=func.clock_timestamp(),
        )
        self.session.add(message)
        await self.session.flush()
        await self.session.refresh(message)
        return message

    async def last_turns(
        self, user_id: uuid.UUID, thread_id: uuid.UUID, n: int = 4
    ) -> list[TutorMessage]:
        """The last ``n`` messages in chronological order."""
        stmt = (
            select(TutorMessage)
            .where(TutorMessage.user_id == user_id, TutorMessage.thread_id == thread_id)
            .order_by(TutorMessage.created_at.desc(), TutorMessage.role.asc())
            .limit(n)
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        rows.reverse()
        return rows

    async def set_title_if_empty(
        self, user_id: uuid.UUID, thread_id: uuid.UUID, title: str
    ) -> None:
        await self.session.execute(
            update(TutorThread)
            .where(
                TutorThread.id == thread_id,
                TutorThread.user_id == user_id,
                TutorThread.title.is_(None),
            )
            .values(title=title[:80])
        )
