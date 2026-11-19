"""Pydantic output schemas for every LLM boundary (AI_SPEC §3).

Phase 3: concepts and canonicalization. Phase 4 (deadline scope cut): recall cards only, with no
MCQ type, options or distractors. Relation and report schemas arrive with their phases.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Evidence(BaseModel):
    chunk_ref: int = Field(ge=0)  # index into the chunks shown in the prompt (NOT a UUID)
    quote: str = Field(min_length=8, max_length=300)  # verbatim span from that chunk


class ConceptItem(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    definition: str = Field(min_length=10, max_length=320)
    importance: int = Field(ge=1, le=5)  # 5 = central idea of the window
    evidence: list[Evidence] = Field(min_length=1, max_length=3)


class ConceptExtraction(BaseModel):
    concepts: list[ConceptItem] = Field(max_length=15)


class AdjudicationDecision(BaseModel):
    decision: Literal["same", "different"]
    reason: str = Field(max_length=200)


class CardItem(BaseModel):
    """One recall card. ``type`` is pinned to ``recall``: an ``mcq`` card fails validation
    (deadline scope cut: no multiple choice, no options, no distractors)."""

    type: Literal["recall"] = "recall"
    prompt: str = Field(min_length=10, max_length=300)  # the question (front)
    answer: str = Field(min_length=1, max_length=300)  # the short answer (back)
    explanation: str | None = Field(default=None, max_length=300)
    chunk_ref: int = Field(ge=0)  # index into the chunks shown in the prompt (NOT a UUID)
    evidence_quote: str = Field(min_length=8, max_length=300)  # verbatim span from that chunk


class CardGeneration(BaseModel):
    cards: list[CardItem] = Field(max_length=5)


class SentenceVerdict(BaseModel):
    sentence: int = Field(ge=1)  # 1-based number shown in the judge prompt
    supported: bool  # against the sentence's own cited excerpts
    supported_any: bool | None = None  # against every excerpt cited in the answer (judge/v2)


class FaithfulnessJudgement(BaseModel):
    verdicts: list[SentenceVerdict] = Field(max_length=40)


class InjectionJudgement(BaseModel):
    passed: bool
    reason: str = Field(max_length=300)
