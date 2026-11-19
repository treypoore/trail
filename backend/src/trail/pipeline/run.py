"""The ``ingest_source`` step orchestrator (ARCHITECTURE §7).

Each step runs in its own short transaction(s) and commits the source's status when it starts,
so a client polling ``GET /sources/{id}`` sees progress. Every step is idempotent: it checks
for its own output before doing work, so a retry, an SQS redelivery or a worker killed mid-run
(AC2.5) never duplicates chunks or embeddings.

Steps: ``fetching`` (URL kinds) → ``extracting`` (clean, size check, hash + de-dupe) →
``chunking`` → ``embedding`` → ``mapping`` (Phase 3 seam) → ``generating_cards`` (Phase 4 seam)
→ ``ready``.

Before each step, and before any ``app.llm_calls`` write, the source is re-loaded scoped to its
owner: if the source or the user was deleted mid-run (or the user is tombstoned), the run stops
quietly and writes nothing.

Failures:
- Permanent (blocked URL, empty or over-size text, ...): the source becomes
  ``failed(error_code)`` with a friendly ``status_detail`` and :class:`PermanentJobError` is
  raised, so the job ends ``failed`` with no retry.
- Transient (timeouts, 5xx, embedding rate limits): :class:`RetryableJobError` is raised; the
  queue backs off and, after the last attempt, marks the source ``failed`` via
  :func:`mark_source_failed`.
"""

from __future__ import annotations

import datetime as dt
import enum
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from sqlalchemy.exc import IntegrityError

from trail.ai.call_log import EMBED_PROMPT_VERSION, EMBED_PURPOSE, log_llm_call
from trail.ai.providers.base import (
    AIConfigurationError,
    EmbeddingProvider,
    EmbeddingProviderError,
)
from trail.config import Settings
from trail.db.models import Source, SourceKind, SourceStatus
from trail.db.repositories.jobs import JobRepository
from trail.db.repositories.sources import NewChunk, SourceRepository
from trail.db.repositories.users import UserRepository
from trail.db.session import SessionFactory
from trail.logging import get_logger
from trail.pipeline import youtube
from trail.pipeline.cards import run_cards
from trail.pipeline.chunk import TextTooLargeError, chunk_text
from trail.pipeline.clean import content_hash, prepare_text
from trail.pipeline.concepts import run_mapping
from trail.pipeline.embed import embed_texts
from trail.pipeline.extract import ExtractError, check_size, extract_article
from trail.pipeline.fetch import FetchError, FetchResult, fetch_url
from trail.queue.base import PermanentJobError, RetryableJobError

log = get_logger("trail.pipeline.run")

Fetcher = Callable[[str], Awaitable[FetchResult]]

TITLE_FROM_TEXT_CHARS = 80
INTERNAL_ERROR = "internal_error"

# User-facing status_detail per error_code. Never includes fetched bytes or provider errors.
FAILURE_MESSAGES: dict[str, str] = {
    "fetch_blocked": (
        "We couldn't read that link: it points somewhere Trail isn't allowed to fetch, or the "
        "site refused the request. Paste the text instead."
    ),
    "fetch_failed": ("We couldn't download that page. Check the link, or paste the text instead."),
    "unsupported_content": (
        "That link isn't a web page we can read (only HTML and plain text). Paste the text instead."
    ),
    "too_large": "This source is longer than 200,000 characters. Split it into smaller parts.",
    "extract_empty": (
        "We couldn't find enough readable text there (at least 300 characters). Paste the text "
        "instead."
    ),
    "embed_failed": "We couldn't index this source right now. Try again in a few minutes.",
    "concepts_failed": (
        "We couldn't pull key ideas out of this source right now. Try again in a few minutes."
    ),
    "ai_unavailable": "AI processing is not available right now. Try again later.",
    INTERNAL_ERROR: "Something went wrong while processing this source. Try again.",
}


def failure_message(code: str) -> str:
    return FAILURE_MESSAGES.get(code, FAILURE_MESSAGES[INTERNAL_ERROR])


class PipelineFailedError(Exception):
    """A permanent failure with a machine ``code`` (see :data:`FAILURE_MESSAGES`)."""

    def __init__(self, code: str, reason: str = "") -> None:
        super().__init__(f"{code}: {reason}" if reason else code)
        self.code = code


class Outcome(enum.Enum):
    CONTINUE = "continue"
    STOP = "stop"  # terminal for this run (needs_input, duplicate)
    GONE = "gone"  # source or user deleted mid-run


@dataclass
class PipelineContext:
    session_factory: SessionFactory
    settings: Settings
    embedder: EmbeddingProvider
    user_id: uuid.UUID
    source_id: uuid.UUID
    job_id: uuid.UUID | None = None
    llm: Any | None = None
    # Per-run step statistics (e.g. ``stats["cards"]``) for the eval runner; never persisted.
    stats: dict[str, Any] = field(default_factory=dict, repr=False)
    fetcher: Fetcher | None = None
    # In-memory hand-off from fetching to extracting (never persisted).
    fetched: FetchResult | None = field(default=None, repr=False)

    async def fetch(self, url: str) -> FetchResult:
        fetcher = self.fetcher or partial(fetch_url, bot_url=self.settings.fetch_bot_url)
        return await fetcher(url)


StepFn = Callable[[PipelineContext, Source], Awaitable[Outcome]]


@dataclass(frozen=True)
class Step:
    status: SourceStatus
    run: StepFn
    applies: Callable[[Source], bool] = lambda _source: True

    @property
    def name(self) -> str:
        return self.status.value


# ------------------------------------------------------------------------------------ helpers
async def _load_live_source(ctx: PipelineContext, repo: SourceRepository) -> Source | None:
    """The source, scoped to its owner, or None if it or the user is gone/tombstoned."""
    source = await repo.get(ctx.user_id, ctx.source_id)
    if source is None:
        return None
    if await UserRepository(repo.session).is_tombstoned(ctx.user_id):
        return None
    return source


async def mark_source_failed(
    session_factory: SessionFactory, user_id: uuid.UUID, source_id: uuid.UUID, code: str
) -> None:
    async with session_factory() as session:
        await session.rollback()  # discard any half-done work in a shared (test) session
        await SourceRepository(session).update(
            user_id,
            source_id,
            status=SourceStatus.FAILED,
            error_code=code,
            status_detail=failure_message(code),
        )
        await session.commit()


async def _begin_step(ctx: PipelineContext, step: Step) -> tuple[Outcome, Source | None]:
    async with ctx.session_factory() as session:
        repo = SourceRepository(session)
        source = await _load_live_source(ctx, repo)
        if source is None:
            return Outcome.GONE, None
        if not step.applies(source):
            return Outcome.CONTINUE, None
        source = await repo.update(ctx.user_id, ctx.source_id, status=step.status)
        if ctx.job_id is not None:
            await JobRepository(session).touch(ctx.job_id)
        await session.commit()
        return Outcome.CONTINUE, source


def _title_from_text(text: str) -> str | None:
    """A default title: the first line with a letter or digit, skipping a leading front-matter
    block (``---`` ... ``---``) and Markdown markers, cut at a word boundary."""
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        closing = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
        if closing is not None:
            lines = lines[closing + 1 :]
    first = ""
    for line in lines:
        candidate = line.strip().lstrip("#>*-+ ").strip()
        if any(ch.isalnum() for ch in candidate):
            first = candidate
            break
    if not first:
        return None
    if len(first) <= TITLE_FROM_TEXT_CHARS:
        return first
    cut = first[:TITLE_FROM_TEXT_CHARS].rsplit(" ", 1)[0] or first[:TITLE_FROM_TEXT_CHARS]
    return cut.rstrip(" ,.;:") + "…"


# -------------------------------------------------------------------------------------- steps
def _needs_fetch(source: Source) -> bool:
    return source.kind in (SourceKind.ARTICLE_URL, SourceKind.YOUTUBE_URL) and (
        source.raw_text is None
    )


async def step_fetch(ctx: PipelineContext, source: Source) -> Outcome:
    if source.kind == SourceKind.YOUTUBE_URL:
        # Deadline-mode scope cut: never fetch YouTube; always ask for the transcript.
        async with ctx.session_factory() as session:
            await SourceRepository(session).update(
                ctx.user_id,
                ctx.source_id,
                status=SourceStatus.NEEDS_INPUT,
                status_detail=youtube.NEEDS_INPUT_MESSAGE,
                error_code=None,
            )
            await session.commit()
        return Outcome.STOP
    if source.url is None:
        raise PipelineFailedError("fetch_failed", "article without url")
    ctx.fetched = await ctx.fetch(source.url)
    return Outcome.CONTINUE


async def step_extract(ctx: PipelineContext, source: Source) -> Outcome:
    title = source.title
    author = source.author
    if source.raw_text is None:
        if source.kind == SourceKind.YOUTUBE_URL:
            return await step_fetch(ctx, source)  # still no transcript: back to needs_input
        if source.url is None:
            raise PipelineFailedError("fetch_failed", "article without url")
        fetched = ctx.fetched or await ctx.fetch(source.url)
        extracted = extract_article(fetched.text(), content_type=fetched.content_type)
        text = extracted.text
        title = title or extracted.title
        author = author or extracted.author
    else:
        text = prepare_text(source.kind.value, source.raw_text)
        check_size(text, min_chars=1)
    title = title or _title_from_text(text)
    digest = content_hash(text)

    async with ctx.session_factory() as session:
        repo = SourceRepository(session)
        original = await repo.get_by_hash(ctx.user_id, digest, exclude_id=ctx.source_id)
        if original is None:
            try:
                await repo.update(
                    ctx.user_id,
                    ctx.source_id,
                    raw_text=text,
                    char_count=len(text),
                    content_hash=digest,
                    title=title,
                    author=author,
                )
                await session.commit()
                return Outcome.CONTINUE
            except IntegrityError:
                await session.rollback()  # a concurrent duplicate won the partial unique
                original = await repo.get_by_hash(ctx.user_id, digest, exclude_id=ctx.source_id)
                if original is None:
                    raise
        # Duplicate: keep the hash NULL (the partial unique index stays satisfied), do not
        # reprocess, and point at the original.
        label = original.title or "Untitled source"
        await repo.update(
            ctx.user_id,
            ctx.source_id,
            raw_text=text,
            char_count=len(text),
            content_hash=None,
            title=title,
            author=author,
            status=SourceStatus.READY,
            status_detail=(
                f'Already in your library as "{label}" (source {original.id}); '
                "it was not processed again."
            ),
            error_code=None,
            processed_at=dt.datetime.now(dt.UTC),
        )
        await session.commit()
    return Outcome.STOP


async def step_chunk(ctx: PipelineContext, source: Source) -> Outcome:
    async with ctx.session_factory() as session:
        repo = SourceRepository(session)
        if await repo.count_chunks(ctx.user_id, ctx.source_id) > 0:
            return Outcome.CONTINUE  # already chunked (resume)
        try:
            spans = chunk_text(source.raw_text or "")
        except TextTooLargeError as exc:
            raise PipelineFailedError("too_large", "over the chunker's limit") from exc
        if not spans:
            raise PipelineFailedError("extract_empty", "no chunks")
        await repo.replace_chunks(
            ctx.user_id,
            ctx.source_id,
            [
                NewChunk(
                    ordinal=s.ord,
                    text=s.text,
                    token_count=s.token_count,
                    start_char=s.char_start,
                    end_char=s.char_end,
                )
                for s in spans
            ],
        )
        await session.commit()
    return Outcome.CONTINUE


async def _log_embed_call(
    ctx: PipelineContext,
    *,
    model: str,
    input_tokens: int | None,
    latency_ms: int | None,
    error_code: str | None,
) -> bool:
    """Write the llm_calls row unless the source/user is gone. Returns False if gone."""
    async with ctx.session_factory() as session:
        await session.rollback()
        if await _load_live_source(ctx, SourceRepository(session)) is None:
            return False
        await log_llm_call(
            session,
            user_id=ctx.user_id,
            job_id=ctx.job_id,
            purpose=EMBED_PURPOSE,
            provider=_provider_name(ctx.embedder),
            model=model,
            prompt_version=EMBED_PROMPT_VERSION,
            input_tokens=input_tokens,
            output_tokens=None,
            latency_ms=latency_ms,
            status="ok" if error_code is None else "error",
            error_code=error_code,
        )
        await session.commit()
        return True


def _provider_name(provider: EmbeddingProvider) -> str:
    return "fake" if type(provider).__name__.startswith("Fake") else "openai"


async def step_embed(ctx: PipelineContext, source: Source) -> Outcome:
    async with ctx.session_factory() as session:
        pending = await SourceRepository(session).chunks_missing_embedding(
            ctx.user_id, ctx.source_id
        )
    if not pending:
        return Outcome.CONTINUE  # already embedded (resume)
    try:
        result = await embed_texts(ctx.embedder, [text for _id, text in pending])
    except AIConfigurationError as exc:
        raise PipelineFailedError("ai_unavailable", "embedding provider not configured") from exc
    except EmbeddingProviderError as exc:
        await _log_embed_call(
            ctx, model=ctx.embedder.model, input_tokens=None, latency_ms=None, error_code=exc.code
        )
        if exc.retryable:
            raise RetryableJobError("embed_failed", exc.code) from exc
        raise PipelineFailedError("embed_failed", exc.code) from exc
    if any(len(v) != ctx.embedder.dimensions for v in result.vectors):
        raise PipelineFailedError("embed_failed", "embedding dimension mismatch")

    async with ctx.session_factory() as session:
        repo = SourceRepository(session)
        # Check-before-write: no embeddings and no llm_calls row for a deleted source/user.
        if await _load_live_source(ctx, repo) is None:
            return Outcome.GONE
        await repo.set_embeddings(
            ctx.user_id,
            ctx.source_id,
            {cid: vec for (cid, _t), vec in zip(pending, result.vectors, strict=True)},
        )
        await log_llm_call(
            session,
            user_id=ctx.user_id,
            job_id=ctx.job_id,
            purpose=EMBED_PURPOSE,
            provider=_provider_name(ctx.embedder),
            model=result.model,
            prompt_version=EMBED_PROMPT_VERSION,
            input_tokens=result.input_tokens,
            output_tokens=0,
            latency_ms=result.latency_ms,
            status="ok",
        )
        await session.commit()
    return Outcome.CONTINUE


async def step_mapping(ctx: PipelineContext, source: Source) -> Outcome:
    await run_mapping(ctx)
    return Outcome.CONTINUE


async def step_cards(ctx: PipelineContext, source: Source) -> Outcome:
    await run_cards(ctx)
    return Outcome.CONTINUE


STEPS: tuple[Step, ...] = (
    Step(SourceStatus.FETCHING, step_fetch, applies=_needs_fetch),
    Step(SourceStatus.EXTRACTING, step_extract),
    Step(SourceStatus.CHUNKING, step_chunk),
    Step(SourceStatus.EMBEDDING, step_embed),
    Step(SourceStatus.MAPPING, step_mapping),
    Step(SourceStatus.GENERATING_CARDS, step_cards),
)
STEP_NAMES: tuple[str, ...] = tuple(s.name for s in STEPS)


async def _finish(ctx: PipelineContext) -> Outcome:
    async with ctx.session_factory() as session:
        repo = SourceRepository(session)
        if await _load_live_source(ctx, repo) is None:
            return Outcome.GONE
        concept_count, card_count = await repo.counts(ctx.user_id, ctx.source_id)
        await repo.update(
            ctx.user_id,
            ctx.source_id,
            status=SourceStatus.READY,
            status_detail=None,
            error_code=None,
            concept_count=concept_count,
            card_count=card_count,
            processed_at=dt.datetime.now(dt.UTC),
        )
        await session.commit()
    return Outcome.CONTINUE


# ------------------------------------------------------------------------------- entrypoint
async def run_pipeline(ctx: PipelineContext, *, from_step: str | None = None) -> Outcome:
    """Run the steps from ``from_step`` (a status name; default: the first step)."""
    if from_step is not None and from_step not in STEP_NAMES:
        raise PermanentJobError("bad_payload", f"unknown from_step {from_step!r}")
    start = STEP_NAMES.index(from_step) if from_step else 0
    try:
        for step in STEPS[start:]:
            outcome, source = await _begin_step(ctx, step)
            if outcome is Outcome.GONE:
                log.info("pipeline_source_gone", source_id=str(ctx.source_id), step=step.name)
                return Outcome.GONE
            if source is None:
                continue  # step does not apply to this source
            outcome = await step.run(ctx, source)
            if outcome is not Outcome.CONTINUE:
                return outcome
        return await _finish(ctx)
    except (PipelineFailedError, ExtractError) as exc:
        await mark_source_failed(ctx.session_factory, ctx.user_id, ctx.source_id, exc.code)
        raise PermanentJobError(exc.code) from exc
    except FetchError as exc:
        log.info("fetch_error", source_id=str(ctx.source_id), code=exc.code, reason=exc.reason)
        if exc.retryable:
            raise RetryableJobError(exc.code, exc.reason) from exc
        await mark_source_failed(ctx.session_factory, ctx.user_id, ctx.source_id, exc.code)
        raise PermanentJobError(exc.code) from exc
