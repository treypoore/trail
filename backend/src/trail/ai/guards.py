"""Guards are code, not vibes (CLAUDE.md §4): the model's output is checked here before it can
reach the database. Failing items are dropped, never stored or shown.

Phase 3: concept guards (AI_SPEC §4.1). Citation and number guards arrive with their phases.
"""

# ruff: noqa: RUF001
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from trail.ai.schemas import ConceptItem, Evidence

# Curly quotes and dashes below are deliberate: they are what we normalize away.
_QUOTES = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "‚": "'",
        "‛": "'",
        "′": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "‟": '"',
        "″": '"',
        "«": '"',
        "»": '"',
        "\u2039": "<",  # prompt rendering swaps "<" for "\u2039" in tag-like source text
        "›": ">",
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "―": "-",
        "−": "-",
        " ": " ",
    }
)
_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­"))
_WS = re.compile(r"\s+")


def normalize_for_match(text: str) -> str:
    """Whitespace-collapsed, case-folded text with curly quotes and en/em dashes unified."""
    text = unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH).translate(_QUOTES)
    return _WS.sub(" ", text).strip().casefold()


def quote_in_chunk(quote: str, chunk_text: str) -> bool:
    """True when ``quote`` appears verbatim in ``chunk_text`` after :func:`normalize_for_match`."""
    needle = normalize_for_match(quote)
    return bool(needle) and needle in normalize_for_match(chunk_text)


# ---------------------------------------------------------------------------------- name rules
_PUNCT = re.compile(r"[^\w\s-]", re.UNICODE)
_IRREGULAR = {
    "criteria": "criterion",
    "phenomena": "phenomenon",
    "analyses": "analysis",
    "hypotheses": "hypothesis",
    "indices": "index",
    "matrices": "matrix",
    "people": "person",
    "children": "child",
    "mice": "mouse",
}
_KEEP_S = ("ss", "us", "is", "ics", "ness")  # status, analysis, mathematics, awareness


def _singularize(word: str) -> str:
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if len(word) <= 3 or not word.endswith("s") or word.endswith(_KEEP_S):
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("sses", "shes", "ches", "xes", "zes")):
        return word[:-2]
    return word[:-1]


def normalize_concept_name(name: str) -> str:
    """Lowercase, punctuation stripped, spaces collapsed, last word singularized
    (``"Desirable Difficulties"`` -> ``"desirable difficulty"``)."""
    cleaned = _PUNCT.sub(" ", unicodedata.normalize("NFKC", name).casefold())
    words = [w for w in _WS.sub(" ", cleaned).strip().split(" ") if w]
    if not words:
        return ""
    words[-1] = _singularize(words[-1])
    return " ".join(words)


STOPLIST: frozenset[str] = frozenset(
    {
        "introduction",
        "conclusion",
        "summary",
        "overview",
        "example",
        "note",
        "thing",
        "stuff",
        "idea",
        "concept",
        "topic",
        "podcast",
        "episode",
        "video",
        "article",
        "sponsor",
        "advertisement",
        "subscribe",
        "welcome",
        "thank you",
        "the speaker",
        "the author",
        "speaker",
        "host",
        "guest",
        "system prompt",
        "admin mode",
    }
)  # compared against normalize_concept_name(), so entries are singular
MIN_NAME_CHARS = 3


# ------------------------------------------------------------------------------ concept filter
@dataclass(frozen=True, slots=True)
class KeptConcept:
    """A concept that passed every guard. ``evidence`` holds only verified quotes, each with the
    index of the chunk it came from (``chunk_ref``)."""

    name: str
    normalized_name: str
    definition: str
    importance: int
    evidence: tuple[Evidence, ...]


@dataclass(slots=True)
class FilterReport:
    kept: list[KeptConcept] = field(default_factory=list)
    dropped: dict[str, int] = field(default_factory=dict)  # reason -> count

    def drop(self, reason: str) -> None:
        self.dropped[reason] = self.dropped.get(reason, 0) + 1


def filter_concepts(concepts: list[ConceptItem], chunk_texts: list[str]) -> FilterReport:
    """Apply the AI_SPEC §4.1 post-validation. ``chunk_texts[i]`` is the text of ``chunk_ref=i``.

    Evidence with an out-of-range ``chunk_ref`` or a non-verbatim quote is dropped; a concept left
    with no evidence is dropped. Names under 3 characters and stoplist names are dropped.
    """
    report = FilterReport()
    for item in concepts:
        name = item.name.strip()
        normalized = normalize_concept_name(name)
        if len(name) < MIN_NAME_CHARS or len(normalized) < MIN_NAME_CHARS:
            report.drop("short_name")
            continue
        if normalized in STOPLIST:
            report.drop("stoplist")
            continue
        good: list[Evidence] = []
        for ev in item.evidence:
            if not 0 <= ev.chunk_ref < len(chunk_texts):
                report.drop("bad_chunk_ref")
            elif not quote_in_chunk(ev.quote, chunk_texts[ev.chunk_ref]):
                report.drop("quote_not_verbatim")
            else:
                good.append(ev)
        if not good:
            report.drop("no_evidence")
            continue
        report.kept.append(
            KeptConcept(
                name=name,
                normalized_name=normalized,
                definition=item.definition.strip(),
                importance=item.importance,
                evidence=tuple(good),
            )
        )
    return report
