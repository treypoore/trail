"""``/api/v1/cards``: edit, suspend and soft-delete. Another user's card is a 404, never a 403."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from trail.api.schemas.review import CardOut, CardPatch
from trail.auth import CurrentUser, get_current_user
from trail.db.session import get_session
from trail.errors import ErrorEnvelope
from trail.services import review as service

router = APIRouter(
    prefix="/cards",
    tags=["cards"],
    responses={
        401: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
)


@router.patch("/{card_id}", response_model=CardOut)
async def patch_card(
    card_id: uuid.UUID,
    body: CardPatch,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CardOut:
    return await service.patch_card(session, user.id, card_id, body)


@router.delete("/{card_id}", status_code=204, response_class=Response)
async def delete_card(
    card_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    await service.delete_card(session, user.id, card_id)
    return Response(status_code=204)
