"""Tutor thread CRUD and the pre-LLM gates. The answering itself is ``services/tutor.py``."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from trail.api.schemas.tutor import (
    MessageOut,
    SegmentOut,
    ThreadDetail,
    ThreadOut,
)
from trail.db.models import TutorMessage, TutorThread
from trail.db.repositories.tutor import TutorRepository
from trail.errors import NotFoundError

THREAD_NOT_FOUND = "Thread not found"


def thread_out(thread: TutorThread) -> ThreadOut:
    return ThreadOut.model_validate(
        {
            "id": thread.id,
            "title": thread.title,
            "scope": thread.scope,
            "created_at": thread.created_at,
        }
    )


def message_out(message: TutorMessage) -> MessageOut:
    segments = (
        [SegmentOut.model_validate(s) for s in message.segments]
        if message.segments is not None
        else None
    )
    return MessageOut(
        id=message.id,
        role=message.role,  # type: ignore[arg-type]
        content=message.content,
        segments=segments,
        grounded=message.grounded,
        partial=bool(message.partial),
        created_at=message.created_at,
    )


async def create_thread(
    session: AsyncSession, user_id: uuid.UUID, scope: dict[str, str]
) -> ThreadOut:
    repo = TutorRepository(session)
    if scope["type"] != "all":
        target = uuid.UUID(scope["id"])
        if not await repo.scope_target_exists(user_id, scope["type"], target):
            raise NotFoundError(f"{scope['type'].capitalize()} not found")
    thread = await repo.create_thread(user_id, scope)
    await session.commit()
    return thread_out(thread)


async def list_threads(session: AsyncSession, user_id: uuid.UUID) -> list[ThreadOut]:
    return [thread_out(t) for t in await TutorRepository(session).list_threads(user_id)]


async def require_thread(
    session: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID
) -> TutorThread:
    thread = await TutorRepository(session).get_thread(user_id, thread_id)
    if thread is None:
        raise NotFoundError(THREAD_NOT_FOUND)
    return thread


async def get_thread_detail(
    session: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID
) -> ThreadDetail:
    thread = await require_thread(session, user_id, thread_id)
    messages = await TutorRepository(session).list_messages(user_id, thread_id)
    return ThreadDetail(thread=thread_out(thread), messages=[message_out(m) for m in messages])
