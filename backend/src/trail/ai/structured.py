"""The one door for structured LLM calls (CLAUDE.md §4.1, AI_SPEC §1).

``call_structured`` validates the reply against a Pydantic model, retries ONCE with the validation
error appended (previous assistant text unchanged, then a user message with the errors), logs
EVERY attempt to ``app.llm_calls`` (with ``prompt_version``), and raises ``AIOutputInvalidError``
when the retry also fails. Never pass unvalidated model text on.

Provider errors (``LLMProviderError``) are logged and re-raised without a validation retry; the
SDK already retried 429/5xx.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import IntegrityError

from trail.ai.call_log import log_llm_call
from trail.ai.prompts import Prompt
from trail.ai.providers.base import LLMProvider, LLMProviderError, StructuredRaw
from trail.db.session import SessionFactory
from trail.logging import get_logger

log = get_logger("trail.ai.structured")

DEFAULT_MAX_TOKENS = 4096
_MAX_ERRORS_SHOWN = 8


class AIOutputInvalidError(Exception):
    """The model's output failed validation twice. ``reason`` is a short, safe description."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _describe(exc: ValidationError) -> str:
    parts = [
        f"{'.'.join(str(p) for p in e['loc']) or '<root>'}: {e['msg']}"
        for e in exc.errors()[:_MAX_ERRORS_SHOWN]
    ]
    return "; ".join(parts)


async def _log_attempt(
    session_factory: SessionFactory,
    llm: LLMProvider,
    *,
    user_id: uuid.UUID | None,
    job_id: uuid.UUID | None,
    purpose: str,
    model: str,
    prompt_version: str,
    raw: StructuredRaw | None,
    error_code: str | None,
) -> None:
    is_fake = llm.provider_name == "fake"
    async with session_factory() as session:
        try:
            await log_llm_call(
                session,
                user_id=user_id,
                job_id=job_id,
                purpose=purpose,
                provider=llm.provider_name,
                model=model,
                prompt_version=prompt_version,
                input_tokens=raw.input_tokens if raw else None,
                output_tokens=raw.output_tokens if raw else None,
                cache_read_tokens=raw.cache_read_tokens if raw else None,
                latency_ms=raw.latency_ms if raw else None,
                status="ok" if error_code is None else "error",
                error_code=error_code,
                cost_usd=Decimal(0) if is_fake else None,
            )
            await session.commit()
        except IntegrityError:
            # The user was deleted mid-run: there is no one to attribute the call to.
            await session.rollback()
            log.warning("llm_call_log_skipped", purpose=purpose)


async def call_structured[T: BaseModel](
    llm: LLMProvider,
    session_factory: SessionFactory,
    *,
    user_id: uuid.UUID | None,
    job_id: uuid.UUID | None,
    purpose: str,
    model: str,
    prompt: Prompt,
    user_content: str,
    schema: type[T],
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> T:
    messages: list[dict[str, Any]] = [{"role": "user", "content": user_content}]
    reason = "invalid output"
    for attempt in (1, 2):
        try:
            raw = await llm.structured(
                purpose=purpose,
                model=model,
                system=prompt.text,
                messages=messages,
                schema=schema,
                max_tokens=max_tokens,
            )
        except LLMProviderError as exc:
            await _log_attempt(
                session_factory,
                llm,
                user_id=user_id,
                job_id=job_id,
                purpose=purpose,
                model=model,
                prompt_version=prompt.version,
                raw=None,
                error_code=exc.code,
            )
            raise

        truncated = raw.stop_reason == "max_tokens"
        parsed: T | None = None
        error_text = ""
        if truncated:
            error_text = "the output was cut off (max_tokens); return a shorter answer"
        else:
            try:
                parsed = schema.model_validate_json(raw.raw_text)
            except ValidationError as exc:
                error_text = _describe(exc)
        await _log_attempt(
            session_factory,
            llm,
            user_id=user_id,
            job_id=job_id,
            purpose=purpose,
            model=model,
            prompt_version=prompt.version,
            raw=raw,
            error_code=None if parsed is not None else "invalid_output",
        )
        if parsed is not None:
            return parsed
        reason = "output truncated" if truncated else f"validation failed: {error_text[:300]}"
        if attempt == 1:
            messages = [
                *messages,
                {"role": "assistant", "content": raw.raw_text or "(empty output)"},
                {
                    "role": "user",
                    "content": (
                        f"Your previous output failed validation: {error_text}. "
                        "Return corrected output as a single JSON object that matches the schema."
                    ),
                },
            ]
    raise AIOutputInvalidError(reason)
