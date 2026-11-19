"""``/api/v1/concepts``: list, detail, edit, merge and delete. Thin; logic is in the service.

Another user's concept is always a 404, never a 403.
"""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from trail.api.schemas.concepts import (
    ConceptDetail,
    ConceptList,
    ConceptPatch,
    MergeRequest,
)
from trail.auth import CurrentUser, get_current_user
from trail.db.session import get_session
from trail.errors import ErrorEnvelope
from trail.services import concepts as service

router = APIRouter(
    prefix="/concepts",
    tags=["concepts"],
    responses={401: {"model": ErrorEnvelope}, 422: {"model": ErrorEnvelope}},
)

_NOT_FOUND = {404: {"model": ErrorEnvelope}}


@router.get("", response_model=ConceptList)
async def list_concepts(
    source_id: uuid.UUID | None = None,
    q: str | None = Query(default=None, max_length=200),
    sort: Literal["importance", "mastery", "recent"] = "importance",
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=200),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ConceptList:
    items, next_cursor = await service.list_concepts(
        session, user.id, limit=limit, source_id=source_id, q=q, sort=sort, cursor=cursor
    )
    return ConceptList(items=items, next_cursor=next_cursor)


@router.get("/{concept_id}", response_model=ConceptDetail, responses=_NOT_FOUND)
async def get_concept(
    concept_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ConceptDetail:
    return await service.get_concept(session, user.id, concept_id)


@router.patch(
    "/{concept_id}",
    response_model=ConceptDetail,
    responses={**_NOT_FOUND, 409: {"model": ErrorEnvelope}},
)
async def patch_concept(
    concept_id: uuid.UUID,
    body: ConceptPatch,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ConceptDetail:
    return await service.patch_concept(session, user.id, concept_id, body)


@router.post("/{concept_id}/merge", response_model=ConceptDetail, responses=_NOT_FOUND)
async def merge_concept(
    concept_id: uuid.UUID,
    body: MergeRequest,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ConceptDetail:
    return await service.merge_concept(session, user.id, concept_id, body.into_id)


@router.delete("/{concept_id}", status_code=204, response_class=Response, responses=_NOT_FOUND)
async def delete_concept(
    concept_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    await service.delete_concept(session, user.id, concept_id)
    return Response(status_code=204)
