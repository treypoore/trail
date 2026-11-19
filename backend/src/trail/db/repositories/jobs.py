"""``app.jobs``: enqueue (upsert on ``dedupe_key``) and the worker's state transitions.

User-facing methods (:meth:`JobRepository.upsert`, :meth:`get_for_user`, :meth:`delete_for_source`)
take ``user_id``. The worker-side methods (:meth:`claim_next`, :meth:`mark_*`,
:meth:`requeue_stale`) are the documented exception: the queue is system-wide, a worker claims
whatever job is next, and the job row carries its own ``user_id`` for the handler to scope by.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from trail.db.models import Job, JobStatus
from trail.db.repositories.base import UserScopedRepository


@dataclass(frozen=True, slots=True)
class ClaimedJob:
    id: uuid.UUID
    type: str
    user_id: uuid.UUID | None
    payload: dict[str, Any]
    attempts: int  # including the current attempt


def _claimed(job: Job) -> ClaimedJob:
    return ClaimedJob(
        id=job.id,
        type=job.type,
        user_id=job.user_id,
        payload=dict(job.payload or {}),
        attempts=job.attempts,
    )


class JobRepository(UserScopedRepository):
    # ------------------------------------------------------------------ user-scoped (API side)
    async def upsert(
        self,
        user_id: uuid.UUID,
        *,
        type: str,
        dedupe_key: str,
        payload: dict[str, Any],
        reset: bool,
    ) -> uuid.UUID:
        """Insert the job, or return the existing one for ``dedupe_key``.

        With ``reset=True`` an existing row is put back to ``queued`` with ``attempts=0``,
        ``run_after=now()`` and the new ``payload`` (retry / PATCH-resume). It is never
        duplicated. Only rows owned by ``user_id`` are reset.
        """
        stmt = insert(Job).values(
            user_id=user_id, type=type, dedupe_key=dedupe_key, payload=payload
        )
        if reset:
            stmt = stmt.on_conflict_do_update(
                index_elements=[Job.dedupe_key],
                set_={
                    "status": JobStatus.QUEUED,
                    "attempts": 0,
                    "run_after": func.now(),
                    "updated_at": func.now(),
                    "last_error": None,
                    "payload": stmt.excluded.payload,
                },
                where=Job.user_id == user_id,
            )
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=[Job.dedupe_key])
        job_id = (await self.session.execute(stmt.returning(Job.id))).scalar_one_or_none()
        if job_id is not None:
            return job_id
        existing = await self.session.execute(
            select(Job.id).where(Job.dedupe_key == dedupe_key, Job.user_id == user_id)
        )
        found = existing.scalar_one_or_none()
        if found is None:  # the key belongs to another user: never touch it
            raise LookupError("dedupe_key is not owned by this user")
        return found

    async def get_for_user(self, user_id: uuid.UUID, job_id: uuid.UUID) -> Job | None:
        result = await self.session.execute(
            select(Job).where(Job.id == job_id, Job.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def delete_for_source(self, user_id: uuid.UUID, source_id: uuid.UUID) -> None:
        await self.session.execute(
            delete(Job).where(
                Job.user_id == user_id,
                Job.dedupe_key.like(f"ingest_source:{source_id}:%"),
            )
        )

    # ------------------------------------------------------------- worker side (system-wide)
    async def claim_next(self) -> ClaimedJob | None:
        """Lock the next due queued job (SKIP LOCKED), mark it running, attempts + 1.

        The caller commits right away, so the row lock is held only for this short transaction.
        """
        candidate = (
            select(Job.id)
            .where(Job.status == JobStatus.QUEUED, Job.run_after <= func.now())
            .order_by(Job.run_after, Job.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        stmt = (
            update(Job)
            .where(Job.id == candidate)
            .values(status=JobStatus.RUNNING, attempts=Job.attempts + 1, updated_at=func.now())
            .returning(Job)
            .execution_options(synchronize_session=False)
        )
        job = (await self.session.execute(stmt)).scalar_one_or_none()
        return None if job is None else _claimed(job)

    async def claim_by_id(
        self, job_id: uuid.UUID, stale_lease: dt.timedelta
    ) -> tuple[ClaimedJob | None, Job | None]:
        """Claim one specific job (SQS delivery): ``queued`` and due, or ``running`` with a
        heartbeat older than ``stale_lease`` (its Lambda died). Marks it running, attempts + 1.

        Returns ``(claimed, None)`` on success. Otherwise ``(None, row)`` with the current row
        (``None`` if it does not exist) so the caller can tell a duplicate delivery of a finished
        job from one that is not due yet.
        """
        due = (Job.status == JobStatus.QUEUED) & (Job.run_after <= func.now())
        stale = (Job.status == JobStatus.RUNNING) & (Job.updated_at < func.now() - stale_lease)
        stmt = (
            update(Job)
            .where(Job.id == job_id, due | stale)
            .values(status=JobStatus.RUNNING, attempts=Job.attempts + 1, updated_at=func.now())
            .returning(Job)
            .execution_options(synchronize_session=False)
        )
        job = (await self.session.execute(stmt)).scalar_one_or_none()
        if job is not None:
            return _claimed(job), None
        current = (
            await self.session.execute(
                select(Job).where(Job.id == job_id).execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        return None, current

    async def get(self, job_id: uuid.UUID) -> ClaimedJob | None:
        job = (await self.session.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
        return None if job is None else _claimed(job)

    async def touch(self, job_id: uuid.UUID) -> None:
        """Heartbeat: a running job whose ``updated_at`` is fresh is not considered stale."""
        await self.session.execute(
            update(Job).where(Job.id == job_id).values(updated_at=func.now())
        )

    async def mark_succeeded(self, job_id: uuid.UUID) -> None:
        await self._set(job_id, status=JobStatus.SUCCEEDED, last_error=None)

    async def mark_failed(self, job_id: uuid.UUID, error: str) -> None:
        """Permanent failure: no retry."""
        await self._set(job_id, status=JobStatus.FAILED, last_error=error)

    async def mark_dead(self, job_id: uuid.UUID, error: str) -> None:
        await self._set(job_id, status=JobStatus.DEAD, last_error=error)

    async def schedule_retry(self, job_id: uuid.UUID, error: str, delay: dt.timedelta) -> None:
        await self.session.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(
                status=JobStatus.QUEUED,
                last_error=error,
                run_after=func.now() + delay,
                updated_at=func.now(),
            )
        )

    async def requeue_stale(self, lease: dt.timedelta) -> int:
        """Put ``running`` jobs whose heartbeat is older than ``lease`` back to ``queued``.

        Covers a worker that died mid-job (AC2.5). ``attempts`` is kept, so a job that keeps
        killing its worker still ends up ``dead``.
        """
        result = await self.session.execute(
            update(Job)
            .where(Job.status == JobStatus.RUNNING, Job.updated_at < func.now() - lease)
            .values(status=JobStatus.QUEUED, run_after=func.now(), updated_at=func.now())
        )
        return int(getattr(result, "rowcount", 0) or 0)

    async def _set(self, job_id: uuid.UUID, **values: Any) -> None:
        await self.session.execute(
            update(Job).where(Job.id == job_id).values(updated_at=func.now(), **values)
        )
