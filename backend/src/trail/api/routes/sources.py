"""``/api/v1/sources``: create, list, detail, patch, retry, delete and chunk lookup.

Thin: logic is in ``services/sources.py``. Another user's source is always a 404, never a 403.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from trail.api.deps import get_app_settings, get_job_queue
from trail.api.schemas.sources import (
    DETAIL_PREVIEW_CHARS,
    ChunkOut,
    CreateSourceResponse,
    RetrySourceResponse,
    SourceCreate,
    SourceDetail,
    SourceList,
    SourceOut,
    SourcePatch,
)
from trail.auth import CurrentUser, get_current_user
from trail.config import Settings
from trail.db.models import Source, SourceStatus
from trail.db.session import get_session
from trail.errors import ErrorEnvelope
from trail.queue.base import JobQueue
from trail.services import sources as service

router = APIRouter(
    prefix="/sources",
    tags=["sources"],
    responses={401: {"model": ErrorEnvelope}, 422: {"model": ErrorEnvelope}},
)

_NOT_FOUND = {404: {"model": ErrorEnvelope}}
_CONFLICT = {409: {"model": ErrorEnvelope}}


def _detail(source: Source) -> SourceDetail:
    text = source.raw_text
    return SourceDetail(
        **SourceOut.model_validate(source).model_dump(),
        text_preview=None if text is None else text[:DETAIL_PREVIEW_CHARS],
        text_truncated=text is not None and len(text) > DETAIL_PREVIEW_CHARS,
    )


@router.post(
    "",
    status_code=202,
    response_model=CreateSourceResponse,
    responses={
        200: {"model": CreateSourceResponse, "description": "Duplicate: existing source, no job"},
        413: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
)
async def create_source(
    body: SourceCreate,
    response: Response,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    queue: JobQueue = Depends(get_job_queue),
    settings: Settings = Depends(get_app_settings),
) -> CreateSourceResponse:
    result = await service.create_source(session, queue, settings, user.id, body)
    if result.duplicate:
        response.status_code = 200
    return CreateSourceResponse(
        source=SourceOut.model_validate(result.source),
        job_id=result.job_id,
        duplicate=result.duplicate,
    )


@router.get("", response_model=SourceList)
async def list_sources(
    status: SourceStatus | None = None,
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=200),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SourceList:
    items, next_cursor = await service.list_sources(
        session, user.id, limit=limit, status=status, q=q, cursor=cursor
    )
    return SourceList(items=[SourceOut.model_validate(s) for s in items], next_cursor=next_cursor)


@router.get("/{source_id}", response_model=SourceDetail, responses=_NOT_FOUND)
async def get_source(
    source_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SourceDetail:
    return _detail(await service.get_source(session, user.id, source_id))


@router.patch(
    "/{source_id}",
    response_model=SourceDetail,
    responses={**_NOT_FOUND, **_CONFLICT, 413: {"model": ErrorEnvelope}},
)
async def patch_source(
    source_id: uuid.UUID,
    body: SourcePatch,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    queue: JobQueue = Depends(get_job_queue),
) -> SourceDetail:
    return _detail(await service.patch_source(session, queue, user.id, source_id, body))


@router.post(
    "/{source_id}/retry",
    status_code=202,
    response_model=RetrySourceResponse,
    responses={**_NOT_FOUND, **_CONFLICT},
)
async def retry_source(
    source_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    queue: JobQueue = Depends(get_job_queue),
) -> RetrySourceResponse:
    source, job_id = await service.retry_source(session, queue, user.id, source_id)
    return RetrySourceResponse(source=SourceOut.model_validate(source), job_id=job_id)


@router.delete("/{source_id}", status_code=204, response_class=Response, responses=_NOT_FOUND)
async def delete_source(
    source_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    await service.delete_source(session, user.id, source_id)
    return Response(status_code=204)


@router.get("/{source_id}/chunks/{chunk_id}", response_model=ChunkOut, responses=_NOT_FOUND)
async def get_chunk(
    source_id: uuid.UUID,
    chunk_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChunkOut:
    return ChunkOut.model_validate(await service.get_chunk(session, user.id, source_id, chunk_id))
