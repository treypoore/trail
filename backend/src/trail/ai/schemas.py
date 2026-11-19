"""Pydantic output schemas for every LLM boundary (AI_SPEC §3).

Phase 3 scope: concepts and canonicalization only. Relation, card and report schemas arrive
with their phases.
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
