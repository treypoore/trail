"""The grounded tutor: ``ask`` (AI_SPEC §7, CLAUDE.md §4.3: grounded or silent).

Flow: thread ownership (404) -> embed the question -> hybrid retrieval in the thread's scope ->
relevance floor (no LLM call below it) -> ``grounded_answer`` over ``search_result`` blocks ->
``validate_citations`` (forged or stray citations dropped; a non-refusal answer with zero valid
citations is replaced by the not-in-sources response) -> ONE transaction that stores the user
message and the assistant message.

The route (``api/routes/tutor.py``) runs the ownership check, the global budget (503) and the
daily quota (429, committed before the LLM call, never refunded) BEFORE calling ``ask``; pass
``enforce_limits=True`` to have ``ask`` do the budget and quota itself (evals and scripts that
call the service directly). Never both: that would count a question twice.

Never logs the question or source text. Any provider failure or timeout is 503 ``ai_unavailable``
and NO assistant message (and no user message) is stored.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import re
import time
import uuid
from decimal import Decimal
from typing import Any

from trail.ai.call_log import log_llm_call
from trail.ai.guards import TutorAnswer, not_in_sources, validate_citations
from trail.ai.pricing import estimate_cost_usd
from trail.ai.prompts import load_prompt
from trail.ai.providers.base import (
    AIConfigurationError,
    EmbeddingProvider,
    EmbeddingProviderError,
    GroundedRaw,
    LLMProvider,
    LLMProviderError,
    SearchResultInput,
)
from trail.ai.retrieval import RetrievalResult, Retrieved, parse_scope, retrieve
from trail.api.schemas.tutor import MessageOut as TutorMessageOut
from trail.config import Settings
from trail.db.repositories.sources import UsageRepository
from trail.db.repositories.tutor import TutorRepository
from trail.db.session import SessionFactory
from trail.errors import AppError, NotFoundError
from trail.logging import get_logger
from trail.services.limits import check_global_budget, consume_tutor_quota
from trail.services.tutor_threads import THREAD_NOT_FOUND, message_out

log = get_logger("trail.services.tutor")

PROMPT_NAME, PROMPT_VERSION = "tutor", "v3"
HISTORY_TURNS = 4
HISTORY_CHARS = 1500  # per prior turn
TITLE_CHARS = 120
REFUND_CODES = frozenset({"llm_timeout", "llm_unavailable", "llm_unreachable", "TimeoutError"})
MAX_TOKENS = 600
DEADLINE_S = 26.0  # one question must finish inside API Gateway's 30 s (Lambda timeout 29 s)
EMBED_DEADLINE_S = 8.0  # the question embedding (provider retries included) gets its own cap
AI_UNAVAILABLE_MESSAGE = "The tutor is unavailable right now. Please try again in a moment."

__all__ = ["TutorMessageOut", "ask"]


def _unavailable() -> AppError:
    return AppError("ai_unavailable", AI_UNAVAILABLE_MESSAGE, 503)


def _history(rows: list[Any]) -> list[dict[str, str]]:
    """Prior turns as plain text, alternating user/assistant, starting with a user turn and
    ending with an assistant turn (the new question follows). Never old search results."""
    turns: list[dict[str, str]] = []
    for row in rows:
        if row.role not in ("user", "assistant") or not row.content:
            continue
        if turns and turns[-1]["role"] == row.role:
            turns[-1]["content"] = (turns[-1]["content"] + "\n" + row.content)[:HISTORY_CHARS]
        elif turns or row.role == "user":
            turns.append({"role": row.role, "content": row.content[:HISTORY_CHARS]})
    if turns and turns[-1]["role"] == "user":
        turns.pop()
    return turns


_CONTROL = re.compile(r"[\x00-\x1f\x7f\u200b-\u200f\u2028-\u202e\u2060\ufeff]")


def _clean_title(title: str) -> str:
    """A source title goes into the model-visible ``title``: no control characters, short."""
    return _CONTROL.sub(" ", title).strip()[:TITLE_CHARS] or "Untitled source"


def _result_blocks(items: list[Retrieved]) -> list[SearchResultInput]:
    return [
        SearchResultInput(
            source=f"chunk:{r.chunk_id}",
            title=f"{_clean_title(r.source_title)} · part {r.ordinal + 1}",
            text=r.text,
        )
        for r in items
    ]


def _embedder_provider(embedder: EmbeddingProvider) -> str:
    return "fake" if type(embedder).__name__.startswith("Fake") else "openai"


async def _log_call(
    session_factory: SessionFactory,
    *,
    user_id: uuid.UUID,
    purpose: str,
    provider: str,
    model: str,
    prompt_version: str,
    raw_tokens: tuple[int, int, int] | None,
    latency_ms: int | None,
    error_code: str | None,
) -> None:
    """Own session, own commit: a failed call is still logged."""
    fake = provider == "fake"
    input_tokens, output_tokens, cache_read = raw_tokens or (None, None, None)
    async with session_factory() as session:
        await log_llm_call(
            session,
            user_id=user_id,
            purpose=purpose,
            provider=provider,
            model=model,
            prompt_version=prompt_version,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_tokens=cache_read,
            latency_ms=latency_ms,
            status="ok" if error_code is None else "error",
            error_code=error_code,
            cost_usd=Decimal(0) if fake else None,
        )
        await session.commit()


async def _embed_question(
    session_factory: SessionFactory, embedder: EmbeddingProvider, user_id: uuid.UUID, question: str
) -> list[float]:
    provider = _embedder_provider(embedder)
    try:
        result = await embedder.embed([question])
    except (EmbeddingProviderError, AIConfigurationError) as exc:
        code = getattr(exc, "code", "embed_unconfigured")
        await _log_call(
            session_factory,
            user_id=user_id,
            purpose="embed_question",
            provider=provider,
            model=embedder.model,
            prompt_version="none",
            raw_tokens=None,
            latency_ms=None,
            error_code=code,
        )
        raise _unavailable() from exc
    await _log_call(
        session_factory,
        user_id=user_id,
        purpose="embed_question",
        provider=provider,
        model=result.model,
        prompt_version="none",
        raw_tokens=(result.input_tokens, 0, 0),
        latency_ms=result.latency_ms,
        error_code=None,
    )
    return result.vectors[0]


async def _generate(
    session_factory: SessionFactory,
    llm: LLMProvider,
    settings: Settings,
    *,
    user_id: uuid.UUID,
    history: list[dict[str, str]],
    question: str,
    items: list[Retrieved],
    deadline_s: float = DEADLINE_S,
) -> GroundedRaw | None:
    """The raw answer, or ``None`` when the model refused (shown as not-in-sources)."""
    prompt = load_prompt(PROMPT_NAME, PROMPT_VERSION)
    model = settings.llm_model_smart
    try:
        async with asyncio.timeout(deadline_s):
            raw = await llm.grounded_answer(
                model=model,
                system=prompt.text,
                history=history,
                question=question,
                results=_result_blocks(items),
                max_tokens=MAX_TOKENS,
            )
    except Exception as exc:  # provider error, timeout, anything: grounded or silent
        code = exc.code if isinstance(exc, LLMProviderError) else type(exc).__name__[:40]
        refused = code == "llm_refused"
        await _log_call(
            session_factory,
            user_id=user_id,
            purpose="tutor",
            provider=llm.provider_name,
            model=model,
            prompt_version=prompt.version,
            raw_tokens=None,
            latency_ms=None,
            error_code=code,
        )
        if refused:
            return None  # grounded or silent: a refusal becomes the not-in-sources response
        if code in REFUND_CODES:
            await _refund_quota(session_factory, user_id)
        raise _unavailable() from exc
    # Price by the configured model id when the API reports an unknown snapshot/alias.
    cost_model = raw.model if estimate_cost_usd(raw.model or "", 1) is not None else model
    await _log_call(
        session_factory,
        user_id=user_id,
        purpose="tutor",
        provider=llm.provider_name,
        model=cost_model,
        prompt_version=prompt.version,
        raw_tokens=(raw.input_tokens, raw.output_tokens, raw.cache_read_tokens),
        latency_ms=raw.latency_ms,
        error_code=None,
    )
    return raw


async def _refund_quota(session_factory: SessionFactory, user_id: uuid.UUID) -> None:
    """The provider failed (timeout / 5xx), not the user: give the question back. The count for
    any other failure stays spent (never refunded)."""
    async with session_factory() as session:
        await UsageRepository(session).decrement_tutor_questions(
            user_id, dt.datetime.now(dt.UTC).date()
        )
        await session.commit()


def _segments_json(answer: TutorAnswer) -> list[dict[str, Any]]:
    return [
        {
            "text": seg.text,
            "citations": [
                {
                    "n": c.n,
                    "chunk_id": str(c.chunk_id),
                    "source_id": str(c.source_id),
                    "source_title": c.source_title,
                    "cited_text": c.cited_text,
                }
                for c in seg.citations
            ],
        }
        for seg in answer.segments
    ]


def below_floor(result: RetrievalResult, settings: Settings) -> bool:
    """Relevance floor (AI_SPEC §7.1): weak vector match AND no keyword hit -> skip the LLM."""
    weak = result.best_cosine is None or result.best_cosine < settings.tutor_min_sim
    return weak and result.keyword_hits == 0


async def ask(
    session_factory: SessionFactory,
    llm: LLMProvider,
    embedder: EmbeddingProvider,
    settings: Settings,
    *,
    user_id: uuid.UUID,
    thread_id: uuid.UUID,
    question: str,
    enforce_limits: bool = False,
    capture: dict[str, Any] | None = None,
) -> TutorMessageOut:
    """Answer one question in a thread. ``capture`` (evals/tests only) receives the retrieval
    result, the validated answer and the raw counts; it is never persisted."""
    async with session_factory() as session:
        repo = TutorRepository(session)
        thread = await repo.get_thread(user_id, thread_id)
        if thread is None:
            raise NotFoundError(THREAD_NOT_FOUND)
        scope = parse_scope(thread.scope)
        history = _history(await repo.last_turns(user_id, thread_id, HISTORY_TURNS))
        if enforce_limits:
            await check_global_budget(session, settings)
            await consume_tutor_quota(session, user_id, settings)

    started = time.monotonic()
    try:
        async with asyncio.timeout(EMBED_DEADLINE_S):
            vector = await _embed_question(session_factory, embedder, user_id, question)
    except TimeoutError:
        log.warning("embed_question_timeout")
        raise _unavailable() from None
    async with session_factory() as session:
        result = await retrieve(
            session,
            embedder,
            user_id=user_id,
            question=question,
            scope=scope,
            k=8,
            query_vector=vector,
        )

    if below_floor(result, settings) or not result.items:
        answer = not_in_sources(suppressed=False)
    else:
        raw = await _generate(
            session_factory,
            llm,
            settings,
            user_id=user_id,
            history=history,
            question=question,
            items=result.items,
            # One budget for embed + retrieval + LLM, so the whole request stays under 29 s.
            deadline_s=max(3.0, DEADLINE_S - (time.monotonic() - started)),
        )
        answer = (
            not_in_sources(suppressed=False)
            if raw is None
            else validate_citations(raw, result.items, user_id)
        )
        if answer.suppressed:
            log.warning("ungrounded_suppressed", invalid_citations=answer.invalid_citations)
    if capture is not None:
        capture.update(result=result, answer=answer)

    retrieved_json = [
        {"chunk_id": str(r.chunk_id), "score": round(r.score, 6), "rank": r.rank}
        for r in result.items
    ]
    async with session_factory() as session:  # ONE transaction: both messages or neither
        repo = TutorRepository(session)
        await repo.add_message(user_id, thread_id, "user", question)
        row = await repo.add_message(
            user_id,
            thread_id,
            "assistant",
            answer.text,
            segments=_segments_json(answer),
            grounded=answer.grounded,
            partial=answer.partial,
            retrieved=retrieved_json,
        )
        await repo.set_title_if_empty(user_id, thread_id, question.strip())
        await session.commit()
        return message_out(row)
