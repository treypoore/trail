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
import uuid
from decimal import Decimal
from typing import Any

from trail.ai.call_log import log_llm_call
from trail.ai.guards import TutorAnswer, not_in_sources, validate_citations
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
from trail.db.repositories.tutor import TutorRepository
from trail.db.session import SessionFactory
from trail.errors import AppError, NotFoundError
from trail.logging import get_logger
from trail.services.limits import check_global_budget, consume_tutor_quota
from trail.services.tutor_threads import THREAD_NOT_FOUND, message_out

log = get_logger("trail.services.tutor")

PROMPT_NAME, PROMPT_VERSION = "tutor", "v2"
HISTORY_TURNS = 4
MAX_TOKENS = 600
DEADLINE_S = 26.0  # one question must finish inside API Gateway's 30 s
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
            turns[-1]["content"] += "\n" + row.content
        elif turns or row.role == "user":
            turns.append({"role": row.role, "content": row.content})
    if turns and turns[-1]["role"] == "user":
        turns.pop()
    return turns


def _result_blocks(items: list[Retrieved]) -> list[SearchResultInput]:
    return [
        SearchResultInput(
            source=f"chunk:{r.chunk_id}",
            title=f"{r.source_title} · part {r.ordinal + 1}",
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
) -> GroundedRaw:
    prompt = load_prompt(PROMPT_NAME, PROMPT_VERSION)
    model = settings.llm_model_smart
    try:
        async with asyncio.timeout(DEADLINE_S):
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
        raise _unavailable() from exc
    cost_model = raw.model or model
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

    vector = await _embed_question(session_factory, embedder, user_id, question)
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
        )
        answer = validate_citations(raw, result.items, user_id)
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
