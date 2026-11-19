"""Sources service: create (with de-dupe and the daily limit), list, detail, patch, retry,
delete, and chunk lookup. Every query is scoped to the caller's ``user_id``.

Job creation follows the queue contract: the ``app.jobs`` row is upserted in the same
transaction as the source change, and ``JobQueue.dispatch`` is called after the commit.
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from trail.api.schemas.sources import TEXT_KINDS, SourceCreate, SourcePatch
from trail.config import Settings
from trail.db.models import Chunk, Source, SourceKind, SourceStatus
from trail.db.repositories.jobs import JobRepository
from trail.db.repositories.sources import SourceRepository
from trail.errors import AppError, NotFoundError
from trail.logging import get_logger
from trail.pipeline import youtube
from trail.pipeline.clean import content_hash, prepare_text
from trail.queue.base import INGEST_SOURCE, JobQueue, enqueue_job, ingest_dedupe_key
from trail.services.limits import consume_source_quota

log = get_logger("trail.services.sources")

SOURCE_NOT_FOUND = "Source not found"


@dataclass(frozen=True, slots=True)
class CreateResult:
    source: Source
    job_id: uuid.UUID | None
    duplicate: bool


# -------------------------------------------------------------------------------------- create
async def _enqueue_ingest(
    session: AsyncSession,
    source: Source,
    *,
    reset: bool,
    from_step: str | None = None,
) -> uuid.UUID:
    payload: dict[str, str] = {"source_id": str(source.id)}
    if from_step is not None:
        payload["from_step"] = from_step
    return await enqueue_job(
        session,
        type=INGEST_SOURCE,
        user_id=source.user_id,
        payload=payload,
        dedupe_key=ingest_dedupe_key(source.id, source.pipeline_version),
        reset=reset,
    )


async def _dispatch_or_fail(
    session: AsyncSession, queue: JobQueue, user_id: uuid.UUID, source: Source, job_id: uuid.UUID
) -> Source:
    """Hand the committed job to the queue. If the queue is unreachable (SQS outage) the source
    would sit in ``queued`` forever, so it is marked ``failed(queue_unavailable)`` instead and
    the user can press Retry."""
    try:
        await queue.dispatch(job_id)
    except Exception as exc:
        log.error("job_dispatch_failed", job_id=str(job_id), error=type(exc).__name__)
        failed = await SourceRepository(session).update(
            user_id,
            source.id,
            status=SourceStatus.FAILED,
            error_code="queue_unavailable",
            status_detail="We could not start processing this source. Please retry in a moment.",
        )
        await session.commit()
        return failed or source
    return source


async def create_source(
    session: AsyncSession,
    queue: JobQueue,
    settings: Settings,
    user_id: uuid.UUID,
    body: SourceCreate,
) -> CreateResult:
    repo = SourceRepository(session)
    digest: str | None = None
    char_count: int | None = None
    if body.kind in TEXT_KINDS:
        assert body.text is not None  # enforced by SourceCreate
        prepared = prepare_text(body.kind.value, body.text)
        if not prepared:
            raise AppError("validation_error", "text: has no readable content", 422)
        digest = content_hash(prepared)
        char_count = len(prepared)
        existing = await repo.get_by_hash(user_id, digest)
        if existing is not None:
            return CreateResult(source=existing, job_id=None, duplicate=True)

    await consume_source_quota(session, user_id, settings)

    title = body.title
    if title is None and body.kind == SourceKind.YOUTUBE_URL and body.url:
        video_id = youtube.parse_video_id(body.url)
        title = youtube.default_title(video_id) if video_id else None
    try:
        source = await repo.create(
            user_id,
            kind=body.kind,
            url=body.url,
            title=title,
            raw_text=body.text,
            content_hash=digest,
            char_count=char_count,
            status=SourceStatus.QUEUED,
        )
        job_id = await _enqueue_ingest(session, source, reset=False)
        await session.commit()
    except IntegrityError:
        # A concurrent request inserted the same text first (sources_dedupe).
        await session.rollback()
        if digest is None:
            raise
        existing = await repo.get_by_hash(user_id, digest)
        if existing is None:
            raise
        return CreateResult(source=existing, job_id=None, duplicate=True)
    source = await _dispatch_or_fail(session, queue, user_id, source, job_id)
    log.info("source_created", source_id=str(source.id), kind=source.kind.value)
    return CreateResult(source=source, job_id=job_id, duplicate=False)


# ---------------------------------------------------------------------------------- read paths
async def get_source(session: AsyncSession, user_id: uuid.UUID, source_id: uuid.UUID) -> Source:
    source = await SourceRepository(session).get(user_id, source_id)
    if source is None:
        raise NotFoundError(SOURCE_NOT_FOUND)
    return source


def encode_cursor(source: Source) -> str:
    raw = json.dumps([source.created_at.isoformat(), str(source.id)]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[dt.datetime, uuid.UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        created_at, source_id = json.loads(base64.urlsafe_b64decode(padded))
        return dt.datetime.fromisoformat(created_at), uuid.UUID(source_id)
    except (ValueError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise AppError("validation_error", "cursor: invalid", 422) from exc


async def list_sources(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    limit: int,
    status: SourceStatus | None,
    q: str | None,
    cursor: str | None,
) -> tuple[Sequence[Source], str | None]:
    after = decode_cursor(cursor) if cursor else None
    rows = await SourceRepository(session).list(
        user_id, limit=limit + 1, status=status, q=(q or "").strip() or None, after=after
    )
    items = rows[:limit]
    next_cursor = encode_cursor(items[-1]) if len(rows) > limit and items else None
    return items, next_cursor


async def get_chunk(
    session: AsyncSession, user_id: uuid.UUID, source_id: uuid.UUID, chunk_id: uuid.UUID
) -> Chunk:
    chunk = await SourceRepository(session).get_chunk(user_id, source_id, chunk_id)
    if chunk is None:
        raise NotFoundError("Chunk not found")
    return chunk


# ------------------------------------------------------------------------------------- changes
async def patch_source(
    session: AsyncSession,
    queue: JobQueue,
    user_id: uuid.UUID,
    source_id: uuid.UUID,
    body: SourcePatch,
) -> Source:
    """Rename, and/or supply the transcript while ``needs_input`` (resumes at ``extracting``)."""
    repo = SourceRepository(session)
    source = await get_source(session, user_id, source_id)
    if body.text is not None and source.status != SourceStatus.NEEDS_INPUT:
        raise AppError(
            "conflict", "Text can only be added while the source is waiting for input.", 409
        )
    values: dict[str, object] = {}
    if body.title is not None:
        values["title"] = body.title
    job_id: uuid.UUID | None = None
    if body.text is not None:
        values.update(
            raw_text=body.text,
            content_hash=None,
            char_count=None,
            status=SourceStatus.QUEUED,
            status_detail=None,
            error_code=None,
        )
    updated = await repo.update(user_id, source_id, **values)
    if updated is None:
        raise NotFoundError(SOURCE_NOT_FOUND)
    if body.text is not None:
        job_id = await _enqueue_ingest(session, updated, reset=True, from_step="extracting")
    await session.commit()
    if job_id is not None:
        updated = await _dispatch_or_fail(session, queue, user_id, updated, job_id)
    return updated


async def retry_source(
    session: AsyncSession, queue: JobQueue, user_id: uuid.UUID, source_id: uuid.UUID
) -> tuple[Source, uuid.UUID]:
    source = await get_source(session, user_id, source_id)
    if source.status != SourceStatus.FAILED:
        raise AppError("conflict", "Only a failed source can be retried.", 409)
    updated = await SourceRepository(session).update(
        user_id, source_id, status=SourceStatus.QUEUED, status_detail=None, error_code=None
    )
    if updated is None:
        raise NotFoundError(SOURCE_NOT_FOUND)
    job_id = await _enqueue_ingest(session, updated, reset=True)
    await session.commit()
    updated = await _dispatch_or_fail(session, queue, user_id, updated, job_id)
    return updated, job_id


async def delete_source(session: AsyncSession, user_id: uuid.UUID, source_id: uuid.UUID) -> None:
    if not await SourceRepository(session).delete(user_id, source_id):
        raise NotFoundError(SOURCE_NOT_FOUND)
    await JobRepository(session).delete_for_source(user_id, source_id)
    await session.commit()
    log.info("source_deleted", source_id=str(source_id))
