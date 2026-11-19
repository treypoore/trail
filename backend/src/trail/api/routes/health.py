"""Liveness probe. No auth, no /api/v1 prefix.

``GET /healthz`` is trivial: no DB access. ``GET /healthz?deep=1`` (used by the deploy smoke test)
also runs ``SELECT 1`` and a pgvector operator check against the app's own DB layer, and reports
the pgvector version. It never returns connection strings or driver errors: any failure is the
503 error envelope with a fixed message (details go to the log).
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import text

from trail.db.session import get_session_factory
from trail.errors import AppError, ErrorEnvelope
from trail.logging import get_logger

log = get_logger("trail.health")

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    db: Literal["ok"] | None = None
    pgvector: str | None = None


@router.get(
    "/healthz",
    response_model=HealthResponse,
    response_model_exclude_none=True,
    responses={503: {"model": ErrorEnvelope}},
)
async def healthz(request: Request, deep: bool = False) -> HealthResponse:
    if not deep:
        return HealthResponse()
    try:
        factory = get_session_factory(request)
        async with factory() as session:
            await session.execute(text("SELECT 1"))
            # Resolves the vector type and operator through the app's search_path handling.
            await session.scalar(text("SELECT '[1,2,3]'::vector <=> '[1,2,4]'::vector"))
            version = await session.scalar(
                text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            )
    except Exception as exc:
        log.error("deep_health_failed", error=type(exc).__name__)
        raise AppError("service_unavailable", "A dependency is unavailable.", 503) from None
    return HealthResponse(db="ok", pgvector=str(version))
