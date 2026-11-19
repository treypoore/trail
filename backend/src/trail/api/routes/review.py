"""``/api/v1/review``: the queue, ratings and stats. Thin; logic is in the service."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from trail.api.schemas.review import QueueResponse, ReviewRequest, ReviewResponse, ReviewStats
from trail.auth import CurrentUser, get_current_user
from trail.db.session import get_session
from trail.errors import ErrorEnvelope
from trail.services import review as service

router = APIRouter(
    prefix="/review",
    tags=["review"],
    responses={401: {"model": ErrorEnvelope}, 422: {"model": ErrorEnvelope}},
)


@router.get("/queue", response_model=QueueResponse)
async def get_queue(
    limit: int = Query(default=20, ge=1, le=100),
    concept_id: uuid.UUID | None = None,
    source_id: uuid.UUID | None = None,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> QueueResponse:
    return await service.get_queue(
        session, user.id, limit=limit, concept_id=concept_id, source_id=source_id
    )


@router.get("/stats", response_model=ReviewStats)
async def get_stats(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReviewStats:
    return await service.get_stats(session, user.id)


@router.post(
    "/{card_id}",
    response_model=ReviewResponse,
    responses={404: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}},
)
async def submit_review(
    card_id: uuid.UUID,
    body: ReviewRequest,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReviewResponse:
    return await service.submit_review(
        session,
        user.id,
        card_id,
        rating=body.rating,
        duration_ms=body.duration_ms,
        idempotency_key=idempotency_key,
    )
