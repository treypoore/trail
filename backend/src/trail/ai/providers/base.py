"""Provider protocols and shared types (AI_SPEC §1).

Interface note: AI_SPEC §1 sketches ``embed(texts, *, purpose, user_id) -> list[list[float]]``.
The Phase 2 orchestrator fixed the embedding interface below instead: providers return an
``EmbeddingResult`` (vectors plus usage) and the caller writes the ``app.llm_calls`` row via
``trail.ai.call_log.log_llm_call``, because providers hold no DB session. The LLM provider
protocol arrives in Phase 3 with ``ai/structured.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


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
