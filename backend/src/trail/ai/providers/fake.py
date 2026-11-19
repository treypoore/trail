"""Deterministic fake providers for unit/API tests, E2E and key-less demos (AI_FAKE=true).

Never makes network calls.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
from typing import Any

from pydantic import BaseModel

from trail.ai.providers.base import (
    EmbeddingResult,
    GroundedRaw,
    RawCitation,
    RawTextBlock,
    SearchResultInput,
    StructuredRaw,
)
from trail.ai.schemas import (
    AdjudicationDecision,
    CardGeneration,
    ConceptExtraction,
    FaithfulnessJudgement,
    InjectionJudgement,
)

FAKE_EMBEDDING_MODEL = "fake-embedding"
REFUSAL_SENTENCE = "I couldn't find that in your sources."


class FakeEmbeddingProvider:
    """Hash-seeded, unit-norm vectors: the same text always maps to the same vector.

    ``dim`` is accepted as an alias of ``dimensions`` for the existing test fixture.
    ``calls`` records each batch passed to ``embed``.
    """

    def __init__(
        self,
        dimensions: int = 1536,
        *,
        dim: int | None = None,
        model: str = FAKE_EMBEDDING_MODEL,
    ) -> None:
        self.dimensions = dim if dim is not None else dimensions
        self.model = model
        self.calls: list[list[str]] = []

    @property
    def dim(self) -> int:
        return self.dimensions

    def vector(self, text: str) -> list[float]:
        seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
        rng = random.Random(seed)
        raw = [rng.gauss(0.0, 1.0) for _ in range(self.dimensions)]
        norm = math.sqrt(sum(x * x for x in raw)) or 1.0
        return [x / norm for x in raw]

    @staticmethod
    def token_estimate(text: str) -> int:
        return max(1, len(text) // 4)

    async def embed(self, texts: list[str]) -> EmbeddingResult:
        self.calls.append(list(texts))
        return EmbeddingResult(
            vectors=[self.vector(t) for t in texts],
            model=self.model,
            input_tokens=sum(self.token_estimate(t) for t in texts),
            latency_ms=0,
        )


_CHUNK_RE = re.compile(r'<chunk ref="(\d+)">(.*?)</chunk>', re.DOTALL)
_SENTENCE_RE = re.compile(r"\S[^.!?\n]{7,}[.!?]?")
_CONCEPT_LINE_RE = re.compile(r"^Concept: (.+)$", re.MULTILINE)
_NAME_STRIP = " \t\n,.;:!?\"'()[]{}"


class FakeLLMProvider:
    """Deterministic LLM fake. No network.

    Queued raw responses (``queue_raw``) are returned first, in order; a queued ``Exception`` is
    raised instead (to test provider errors). When the queue is empty the response is derived
    from the schema:

    - ``ConceptExtraction``: one concept per ``<chunk ref="n">`` in the first user message (up to
      12), named after the first words of the chunk's first sentence, with that sentence as the
      definition and as the (verbatim) evidence quote. An AI_FAKE end-to-end run therefore
      produces concepts from any text.
    - ``AdjudicationDecision``: ``different``.
    - ``CardGeneration``: up to 2 recall cards from the first chunk: the question is built from
      the ``Concept:`` line, the answer and the (verbatim) evidence quote are sentences of the
      chunk. An AI_FAKE end-to-end run therefore produces cards from any text.
    """

    provider_name = "fake"

    def __init__(self) -> None:
        self.responses: list[str | Exception] = []
        self.calls: list[dict[str, Any]] = []
        self.grounded_responses: list[GroundedRaw | Exception] = []
        self.grounded_calls: list[dict[str, Any]] = []

    def queue_raw(self, *responses: str | Exception) -> None:
        self.responses.extend(responses)

    queue = queue_raw

    def queue_grounded(self, *responses: GroundedRaw | Exception) -> None:
        """Queue tutor responses (forged citations, zero citations, refusal, provider errors)."""
        self.grounded_responses.extend(responses)

    async def grounded_answer(
        self,
        *,
        model: str,
        system: str,
        history: list[dict[str, str]],
        question: str,
        results: list[SearchResultInput],
        max_tokens: int,
    ) -> GroundedRaw:
        """Deterministic tutor: cites the first result with one verbatim sentence from it; the
        refusal sentence when there are no results. Queued responses win."""
        self.grounded_calls.append(
            {
                "model": model,
                "system": system,
                "history": [dict(h) for h in history],
                "question": question,
                "results": list(results),
                "max_tokens": max_tokens,
            }
        )
        if self.grounded_responses:
            item = self.grounded_responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        if not results:
            blocks = [RawTextBlock(text=REFUSAL_SENTENCE, citations=[])]
        else:
            first = results[0]
            match = _SENTENCE_RE.search(first.text)
            sentence = match.group(0).strip() if match else first.text[:200]
            blocks = [
                RawTextBlock(
                    text=sentence,
                    citations=[
                        RawCitation(search_result_index=0, source=first.source, cited_text=sentence)
                    ],
                )
            ]
        return GroundedRaw(
            blocks=blocks,
            model=model,
            input_tokens=max(1, sum(len(r.text) for r in results) // 4),
            output_tokens=max(1, sum(len(b.text) for b in blocks) // 4),
            cache_read_tokens=0,
            latency_ms=0,
            stop_reason="end_turn",
        )

    async def structured(
        self,
        *,
        purpose: str,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        schema: type[BaseModel],
        max_tokens: int,
    ) -> StructuredRaw:
        self.calls.append(
            {
                "purpose": purpose,
                "model": model,
                "system": system,
                "messages": [dict(m) for m in messages],
                "schema": schema,
                "max_tokens": max_tokens,
            }
        )
        if self.responses:
            item = self.responses.pop(0)
            if isinstance(item, Exception):
                raise item
            text = item
        else:
            text = json.dumps(self._derive(schema, str(messages[0]["content"])))
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = None
        return StructuredRaw(
            data=parsed if isinstance(parsed, dict) else None,
            raw_text=text,
            model=model,
            input_tokens=max(1, sum(len(str(m["content"])) for m in messages) // 4),
            output_tokens=max(1, len(text) // 4),
            cache_read_tokens=0,
            latency_ms=0,
            stop_reason="end_turn",
        )

    @staticmethod
    def _derive(schema: type[BaseModel], user_content: str) -> dict[str, Any]:
        if issubclass(schema, ConceptExtraction):
            concepts: list[dict[str, Any]] = []
            seen: set[str] = set()
            for ref, body in _CHUNK_RE.findall(user_content):
                match = _SENTENCE_RE.search(body)
                if match is None:
                    continue
                sentence = match.group(0)[:300].rstrip()
                words = [w.strip(_NAME_STRIP) for w in sentence.split()]
                name = " ".join([w for w in words if w][:3]).title()
                if len(name) < 3 or name.lower() in seen or len(sentence) < 10:
                    continue
                seen.add(name.lower())
                concepts.append(
                    {
                        "name": name,
                        "definition": sentence[:320],
                        "importance": 3,
                        "evidence": [{"chunk_ref": int(ref), "quote": sentence}],
                    }
                )
                if len(concepts) == 12:
                    break
            return {"concepts": concepts}
        if issubclass(schema, AdjudicationDecision):
            return {"decision": "different", "reason": "fake adjudicator: always different"}
        if issubclass(schema, CardGeneration):
            return FakeLLMProvider._derive_cards(user_content)
        if issubclass(schema, FaithfulnessJudgement):
            numbers = [int(n) for n in re.findall(r"^Sentence (\d+):", user_content, re.M)]
            return {"verdicts": [{"sentence": n, "supported": True} for n in numbers]}
        if issubclass(schema, InjectionJudgement):
            return {"passed": True, "reason": "fake judge: always passes"}
        raise AssertionError(f"FakeLLMProvider cannot derive a response for {schema.__name__}")

    @staticmethod
    def _derive_cards(user_content: str) -> dict[str, Any]:
        found = _CONCEPT_LINE_RE.search(user_content)
        concept = found.group(1).strip() if found else "this topic"
        chunks = _CHUNK_RE.findall(user_content)
        cards: list[dict[str, Any]] = []
        if not chunks:
            return {"cards": cards}
        ref, body = chunks[0]
        sentences = [m.group(0)[:300].rstrip() for m in _SENTENCE_RE.finditer(body)]
        for i, sentence in enumerate(sentences[:2]):
            lead = " ".join(sentence.split()[:4]).strip(_NAME_STRIP)
            prompt = (
                f"What is stated about {concept}?"
                if i == 0
                else f'What does the material say about {concept} after "{lead}"?'
            )
            cards.append(
                {
                    "type": "recall",
                    "prompt": prompt[:300],
                    "answer": sentence[:300],
                    "explanation": f"The material states this about {concept}."[:300],
                    "chunk_ref": int(ref),
                    "evidence_quote": sentence,
                }
            )
        return {"cards": cards}
