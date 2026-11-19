"""Provider protocols and shared types (AI_SPEC §1).

Interface note: AI_SPEC §1 sketches ``embed(texts, *, purpose, user_id) -> list[list[float]]``.
The Phase 2 orchestrator fixed the embedding interface below instead: providers return an
``EmbeddingResult`` (vectors plus usage) and the caller writes the ``app.llm_calls`` row via
``trail.ai.call_log.log_llm_call``, because providers hold no DB session.

Phase 3 LLM interface (also fixed by the orchestrator, departing from the AI_SPEC §1 sketch):
``LLMProvider.structured(...) -> StructuredRaw``. Providers neither validate against the Pydantic
schema nor log; ``trail.ai.structured.call_structured`` does both, once per attempt.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel


@dataclass(slots=True)
class EmbeddingResult:
    vectors: list[list[float]]
    model: str
    input_tokens: int
    latency_ms: int


@runtime_checkable
class EmbeddingProvider(Protocol):
    model: str
    dimensions: int

    async def embed(self, texts: list[str]) -> EmbeddingResult: ...


class AIConfigurationError(RuntimeError):
    """A provider is selected but not configured (for example, a missing API key)."""


class EmbeddingProviderError(RuntimeError):
    """An embedding call failed. ``code`` is safe to store and show; it never holds provider
    response bodies, keys or source text."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass(slots=True)
class StructuredRaw:
    """One raw structured-output response. ``data`` is the parsed JSON when the text parsed as a
    JSON object (a convenience); validation always runs on ``raw_text``."""

    data: dict[str, Any] | None
    raw_text: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    latency_ms: int
    stop_reason: str | None


@dataclass(slots=True)
class SearchResultInput:
    """One retrieved chunk offered to the model as a ``search_result`` block."""

    source: str  # "chunk:<chunk_uuid>"
    title: str
    text: str


@dataclass(slots=True)
class RawCitation:
    search_result_index: int
    source: str
    cited_text: str


@dataclass(slots=True)
class RawTextBlock:
    text: str
    citations: list[RawCitation]


@dataclass(slots=True)
class GroundedRaw:
    """A raw grounded answer: text blocks with their native citations. Not validated."""

    blocks: list[RawTextBlock]
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    latency_ms: int
    stop_reason: str | None


class LLMProviderError(RuntimeError):
    """An LLM call failed. ``code`` is safe to store and show (for example ``llm_rate_limited``,
    ``llm_refused``); it never holds provider response bodies, keys or source text."""

    def __init__(self, code: str, message: str = "", *, retryable: bool = False) -> None:
        super().__init__(message or code)
        self.code = code
        self.retryable = retryable


@runtime_checkable
class LLMProvider(Protocol):
    provider_name: str

    async def structured(
        self,
        *,
        purpose: str,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        schema: type[BaseModel],
        max_tokens: int,
    ) -> StructuredRaw: ...

    async def grounded_answer(
        self,
        *,
        model: str,
        system: str,
        history: list[dict[str, str]],
        question: str,
        results: list[SearchResultInput],
        max_tokens: int,
    ) -> GroundedRaw: ...
