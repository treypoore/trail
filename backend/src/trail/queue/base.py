"""The ``JobQueue`` interface and the shared enqueue path (ARCHITECTURE §7, D3).

Creating a job is two steps in the same request:

1. :func:`enqueue_job` inserts (or resets) the ``app.jobs`` row inside the caller's transaction.
   It upserts on ``dedupe_key``, so a repeat never creates a second row.
2. After the commit, :meth:`JobQueue.dispatch` tells the backend about it. For Postgres that is a
   no-op (the worker polls the table); for SQS it sends ``{"job_id": ...}``.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from trail.config import Settings
from trail.db.repositories.jobs import JobRepository

MAX_ATTEMPTS = 3
BACKOFF_BASE = dt.timedelta(seconds=30)
INGEST_SOURCE = "ingest_source"


class JobQueue(Protocol):
    async def dispatch(self, job_id: uuid.UUID, *, delay_seconds: int = 0) -> None:
        """Hand a committed ``app.jobs`` row to the backend (optionally not before a delay)."""
        ...


class PermanentJobError(Exception):
    """The job cannot succeed by retrying (bad input, blocked URL...). The job ends ``failed``."""

    def __init__(self, error_code: str, message: str = "") -> None:
        super().__init__(message or error_code)
        self.error_code = error_code


class RetryableJobError(Exception):
    """A transient failure with a known ``error_code`` (used if the job ends up ``dead``)."""

    def __init__(self, error_code: str, message: str = "") -> None:
        super().__init__(message or error_code)
        self.error_code = error_code


def backoff_delay(attempts: int) -> dt.timedelta:
    """Delay before the next attempt, after ``attempts`` attempts: 30 s · 2^attempts."""
    return BACKOFF_BASE * (2**attempts)


def ingest_dedupe_key(source_id: uuid.UUID, pipeline_version: int) -> str:
    return f"{INGEST_SOURCE}:{source_id}:v{pipeline_version}"


async def enqueue_job(
    session: AsyncSession,
    *,
    type: str,
    user_id: uuid.UUID,
    payload: dict[str, Any],
    dedupe_key: str,
    reset: bool = False,
) -> uuid.UUID:
    """Insert the job row (ON CONFLICT on ``dedupe_key``) and return its id. Does not commit.

    ``reset=True`` (retry, PATCH-resume) puts an existing row back to ``queued`` with
    ``attempts=0``, ``run_after=now()`` and the new payload, instead of inserting a duplicate.
    """
    return await JobRepository(session).upsert(
        user_id, type=type, dedupe_key=dedupe_key, payload=payload, reset=reset
    )


def build_job_queue(settings: Settings) -> JobQueue:
    if settings.queue_backend == "sqs":
        from trail.queue.sqs import SqsJobQueue

        return SqsJobQueue.from_settings(settings)
    from trail.queue.postgres import PostgresJobQueue

    return PostgresJobQueue()
