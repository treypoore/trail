"""``/api/v1/tutor``: threads and messages. Thin; answering is ``services.tutor.ask``.

Another user's thread (or scope target) is always a 404, never a 403.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from trail.ai.providers import EmbeddingProvider, LLMProvider
from trail.api.deps import get_app_settings, get_embedder, get_llm
from trail.api.schemas.tutor import (
    MessageCreate,
    MessageOut,
    ThreadCreate,
    ThreadDetail,
    ThreadList,
    ThreadOut,
)
from trail.auth import CurrentUser, get_current_user
from trail.config import Settings
from trail.db.session import SessionFactory, get_session, get_session_factory
from trail.errors import ErrorEnvelope
from trail.services import tutor as tutor_service
from trail.services import tutor_threads as threads
from trail.services.limits import check_global_budget, consume_tutor_quota

router = APIRouter(
    prefix="/tutor",
    tags=["tutor"],
    responses={401: {"model": ErrorEnvelope}, 422: {"model": ErrorEnvelope}},
)

_NOT_FOUND = {404: {"model": ErrorEnvelope}}


@router.post("/threads", response_model=ThreadOut, status_code=201, responses=_NOT_FOUND)
async def create_thread(
    body: ThreadCreate,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ThreadOut:
    return await threads.create_thread(session, user.id, body.scope.model_dump(mode="json"))


@router.get("/threads", response_model=ThreadList)
async def list_threads(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ThreadList:
    return ThreadList(items=await threads.list_threads(session, user.id))


@router.get("/threads/{thread_id}", response_model=ThreadDetail, responses=_NOT_FOUND)
async def get_thread(
    thread_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ThreadDetail:
    return await threads.get_thread_detail(session, user.id, thread_id)


@router.post(
    "/threads/{thread_id}/messages",
    response_model=MessageOut,
    responses={
        **_NOT_FOUND,
        429: {"model": ErrorEnvelope},
        503: {"model": ErrorEnvelope},
    },
)
async def post_message(
    thread_id: uuid.UUID,
    body: MessageCreate,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    session_factory: SessionFactory = Depends(get_session_factory),
    settings: Settings = Depends(get_app_settings),
    llm: LLMProvider = Depends(get_llm),
    embedder: EmbeddingProvider = Depends(get_embedder),
) -> MessageOut:
    # Order matters: ownership (404) -> global budget (503, burns no quota) -> daily quota
    # (429; committed before the LLM call and never refunded) -> answer.
    await threads.require_thread(session, user.id, thread_id)
    await check_global_budget(session, settings)
    await consume_tutor_quota(session, user.id, settings)
    return await tutor_service.ask(
        session_factory,
        llm,
        embedder,
        settings,
        user_id=user.id,
        thread_id=thread_id,
        question=body.question,
    )
