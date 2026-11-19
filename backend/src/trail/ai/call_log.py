"""Write one ``app.llm_calls`` row per provider call (AI_SPEC §1, ARCHITECTURE §4).

Column mapping: ``status`` -> ``ok`` (``status == "ok"``), ``error_code`` -> ``error``,
``cost_usd`` -> ``cost_usd_est`` (estimated from ``trail.ai.pricing`` when not given).
``error_code`` must be a short code (for example ``embed_rate_limited``), never a provider
response body, key or source text.

The row is added and flushed on the caller's session; the caller owns the commit. Log failed
calls in a transaction that is committed even when the step fails, or the row is lost with the
rollback.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from trail.ai.pricing import estimate_cost_or_fallback
from trail.db.models import LlmCall

# Embeddings have no prompt; this is logged as their prompt_version (the column is NOT NULL).
EMBED_PROMPT_VERSION = "none"
EMBED_PURPOSE = "embed_chunks"

CallStatus = Literal["ok", "error"]


async def log_llm_call(
    session: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    purpose: str,
    provider: str,
    model: str,
    prompt_version: str,
    input_tokens: int | None,
    output_tokens: int | None,
    latency_ms: int | None,
    status: CallStatus,
    error_code: str | None = None,
    cost_usd: Decimal | None = None,
    job_id: uuid.UUID | None = None,
    cache_read_tokens: int | None = None,
) -> LlmCall:
    if status not in ("ok", "error"):
        raise ValueError(f"status must be 'ok' or 'error', got {status!r}")
    if cost_usd is None and input_tokens is not None:
        cost_usd = estimate_cost_or_fallback(model, input_tokens, output_tokens or 0)
    row = LlmCall(
        user_id=user_id,
        job_id=job_id,
        purpose=purpose,
        provider=provider,
        model=model,
        prompt_version=prompt_version,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_tokens=cache_read_tokens,
        latency_ms=latency_ms,
        cost_usd_est=cost_usd,
        ok=status == "ok",
        error=None if status == "ok" else (error_code or "error"),
    )
    session.add(row)
    await session.flush()
    return row
