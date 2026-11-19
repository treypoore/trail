"""Postgres-backed queue (local dev and tests): the ``app.jobs`` table is the queue.

- :meth:`PostgresJobQueue.dispatch` is a no-op: the committed row is already visible to workers.
- :func:`claim_next_job` runs one short transaction (``FOR UPDATE SKIP LOCKED LIMIT 1``, mark
  ``running``, ``attempts + 1``, commit). The lock is never held while the job runs.
- :func:`requeue_stale_jobs` re-queues ``running`` jobs whose heartbeat (``updated_at``) is older
  than :data:`STALE_LEASE`, which is how a killed worker's job gets picked up again (AC2.5).
"""

from __future__ import annotations

import datetime as dt
import uuid

from trail.db.repositories.jobs import ClaimedJob, JobRepository
from trail.db.session import SessionFactory

# A running job's heartbeat is refreshed at every pipeline step; one older than this is orphaned.
STALE_LEASE = dt.timedelta(seconds=60)


class PostgresJobQueue:
    async def dispatch(self, job_id: uuid.UUID, *, delay_seconds: int = 0) -> None:
        return None


async def claim_next_job(session_factory: SessionFactory) -> ClaimedJob | None:
    async with session_factory() as session:
        job = await JobRepository(session).claim_next()
        await session.commit()
        return job


async def requeue_stale_jobs(
    session_factory: SessionFactory, lease: dt.timedelta = STALE_LEASE
) -> int:
    async with session_factory() as session:
        count = await JobRepository(session).requeue_stale(lease)
        await session.commit()
        return count
