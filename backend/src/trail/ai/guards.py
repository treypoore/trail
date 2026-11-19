"""Guards are code, not vibes (CLAUDE.md §4): the model's output is checked here before it can
reach the database. Failing items are dropped, never stored or shown.

Phase 3: concept guards (AI_SPEC §4.1). Phase 4: card guards (AI_SPEC §5).
Phase 5: tutor citation guard (AI_SPEC §7.3). The number guard arrives with its phase.
"""

# ruff: noqa: RUF001
from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from trail.ai.schemas import CardItem, ConceptItem, Evidence

if TYPE_CHECKING:
    from trail.ai.providers.base import GroundedRaw
    from trail.ai.retrieval import Retrieved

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


# ---------------------------------------------------------------------------------- card guards
CARD_STOPWORDS: frozenset[str] = frozenset(
    {
        "about", "after", "again", "also", "because", "been", "before", "being", "between", "both",
        "could", "does", "each", "even", "from", "have", "having", "here", "into", "just", "like",
        "make", "many", "more", "most", "much", "must", "only", "other", "over", "same", "should",
        "some", "such", "than", "that", "their", "them", "then", "there", "these", "they", "this",
        "those", "through", "under", "very", "was", "were", "what", "when", "where", "which",
        "while", "will", "with", "within", "without", "would", "your", "yours",
    }
)  # fmt: skip
ANSWERABILITY_MIN = 0.5
LEAKAGE_MAX_ANSWER_WORDS = 6
DEDUPE_COSINE = 0.92
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def content_words(text: str) -> set[str]:
    """Non-stopword words of at least 4 characters, plus any token containing a digit."""
    out: set[str] = set()
    for word in _WORD.findall(normalize_for_match(text)):
        if word in CARD_STOPWORDS:
            continue
        if len(word) >= 4 or any(ch.isdigit() for ch in word):
            out.add(word)
    return out


def _word_in(word: str, haystack: set[str]) -> bool:
    if word in haystack:
        return True
    if len(word) >= 5:  # crude stem match: "forgetting" vs "forgets"
        stem = word[:5]
        return any(h.startswith(stem) for h in haystack if len(h) >= 5)
    return False


def answer_overlap(answer: str, chunk_text: str) -> float | None:
    """Share of the answer's content words found in the chunk; ``None`` if it has none."""
    words = content_words(answer)
    if not words:
        return None
    chunk_words = set(_WORD.findall(normalize_for_match(chunk_text)))
    return sum(1 for w in words if _word_in(w, chunk_words)) / len(words)


def leaks_answer(prompt: str, answer: str) -> bool:
    """A short answer (at most 6 words) that appears verbatim inside the question."""
    needle = normalize_for_match(answer).strip(" .,;:!?\"'")
    if not needle or len(needle.split()) > LEAKAGE_MAX_ANSWER_WORDS:
        return False
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", normalize_for_match(prompt)) is not None


def normalize_card_text(text: str) -> str:
    return " ".join(_WORD.findall(normalize_for_match(text)))


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def is_near_duplicate(
    vector: list[float], others: list[list[float]], threshold: float = DEDUPE_COSINE
) -> bool:
    return any(cosine_similarity(vector, o) >= threshold for o in others)


@dataclass(frozen=True, slots=True)
class KeptCard:
    """A card that passed guards 1-4 (schema, evidence, answerability, no leakage)."""

    item: CardItem
    chunk_index: int


@dataclass(slots=True)
class CardFilterReport:
    kept: list[KeptCard] = field(default_factory=list)
    dropped: dict[str, int] = field(default_factory=dict)  # reason -> count
    evidence_checked: int = 0  # cards that reached guard 2
    evidence_passed: int = 0

    def drop(self, reason: str) -> None:
        self.dropped[reason] = self.dropped.get(reason, 0) + 1


def filter_cards(cards: list[CardItem], chunk_texts: list[str]) -> CardFilterReport:
    """AI_SPEC §5 guards 1-4, in order. ``chunk_texts[i]`` is the text of ``chunk_ref=i``.

    Guard 1 (schema) already ran in ``call_structured``; here a ``chunk_ref`` outside the shown
    chunks counts as a schema failure. Guard 5 (dedupe) needs embeddings and lives in
    :mod:`trail.pipeline.cards`. A dropped card is never stored.
    """
    report = CardFilterReport()
    for card in cards:
        if not 0 <= card.chunk_ref < len(chunk_texts):
            report.drop("bad_chunk_ref")
            continue
        chunk = chunk_texts[card.chunk_ref]
        report.evidence_checked += 1
        if not quote_in_chunk(card.evidence_quote, chunk):
            report.drop("quote_not_verbatim")
            continue
        report.evidence_passed += 1
        overlap = answer_overlap(card.answer, chunk)
        if overlap is not None and overlap < ANSWERABILITY_MIN:
            report.drop("answer_not_in_chunk")
            continue
        if leaks_answer(card.prompt, card.answer):
            report.drop("answer_leaked")
            continue
        report.kept.append(KeptCard(item=card, chunk_index=card.chunk_ref))
    return report


# ------------------------------------------------------------------------- tutor citations (§7.3)
REFUSAL_SENTENCE = "I couldn't find that in your sources."
NOT_IN_SOURCES_TEXT = "I couldn't find that in your sources. Try adding a source about it."
PARTIAL_THRESHOLD = 0.30
MAX_CITED_TEXT_CHARS = 1000
CHUNK_PREFIX = "chunk:"


@dataclass(slots=True)
class CitationOut:
    n: int
    chunk_id: uuid.UUID
    source_id: uuid.UUID
    source_title: str
    cited_text: str


@dataclass(slots=True)
class SegmentOut:
    text: str
    citations: list[CitationOut] = field(default_factory=list)


@dataclass(slots=True)
class TutorAnswer:
    segments: list[SegmentOut]
    grounded: bool
    partial: bool
    suppressed: bool  # a non-refusal answer with zero valid citations was replaced
    valid_citations: int  # raw counts for E1
    invalid_citations: int

    @property
    def text(self) -> str:
        return "".join(seg.text for seg in self.segments)


def not_in_sources(*, suppressed: bool, valid: int = 0, invalid: int = 0) -> TutorAnswer:
    return TutorAnswer(
        segments=[SegmentOut(text=NOT_IN_SOURCES_TEXT)],
        grounded=False,
        partial=False,
        suppressed=suppressed,
        valid_citations=valid,
        invalid_citations=invalid,
    )


def _is_refusal(text: str) -> bool:
    plain = normalize_for_match(text).rstrip(".!")
    return plain == normalize_for_match(REFUSAL_SENTENCE).rstrip(".!")


def _resolve_citation(
    cite_index: int,
    cite_source: str,
    cited_text: str,
    retrieved: list[Retrieved],
    user_id: uuid.UUID,
) -> Retrieved | None:
    """The retrieved chunk a citation resolves to, or None when it is forged or stray."""
    if not (0 <= cite_index < len(retrieved)):
        return None
    item = retrieved[cite_index]
    if not cite_source.startswith(CHUNK_PREFIX):
        return None
    try:
        cited_id = uuid.UUID(cite_source[len(CHUNK_PREFIX) :])
    except ValueError:
        return None
    if cited_id != item.chunk_id:  # the index and the source string must agree
        return None
    if item.user_id != user_id:  # ownership, asserted again (a missing owner is rejected too)
        return None
    if not quote_in_chunk(cited_text, item.text):
        return None
    return item


_SENTENCE_END = (".", "!", "?", ":", ";", ")", '"', "”", "'", "’")


def _ends_sentence(text: str) -> bool:
    """True when the text is blank or ends like a finished sentence (or list/quote)."""
    stripped = text.rstrip()
    return not stripped or stripped.endswith(_SENTENCE_END)


def validate_citations(
    raw: GroundedRaw, retrieved: list[Retrieved], user_id: uuid.UUID
) -> TutorAnswer:
    """Keep only citations that resolve to a chunk retrieved for THIS request and owned by the
    user (CLAUDE.md §4.3). Invalid ones are dropped; valid ones are numbered [n] by first
    appearance. A non-refusal answer with zero valid citations is replaced by the
    not-in-sources response."""
    full_text = "".join(b.text for b in raw.blocks)
    numbers: dict[uuid.UUID, int] = {}
    segments: list[SegmentOut] = []
    failed_only: set[int] = set()  # segments whose citations ALL failed validation
    valid = invalid = 0
    for block in raw.blocks:
        if not block.text:
            continue
        seg = SegmentOut(text=block.text)
        seen: set[int] = set()
        seg_valid = 0
        for cite in block.citations:
            item = _resolve_citation(
                cite.search_result_index, cite.source, cite.cited_text, retrieved, user_id
            )
            if item is None:
                invalid += 1
                continue
            valid += 1
            seg_valid += 1
            n = numbers.setdefault(item.chunk_id, len(numbers) + 1)
            if n in seen:
                continue
            seen.add(n)
            seg.citations.append(
                CitationOut(
                    n=n,
                    chunk_id=item.chunk_id,
                    source_id=item.source_id,
                    source_title=item.source_title,
                    cited_text=cite.cited_text[:MAX_CITED_TEXT_CHARS],
                )
            )
        if block.citations and seg_valid == 0:
            failed_only.add(len(segments))
        segments.append(seg)

    if _is_refusal(full_text):
        return TutorAnswer(
            segments=[SegmentOut(text=REFUSAL_SENTENCE)],
            grounded=False,
            partial=False,
            suppressed=False,
            valid_citations=valid,
            invalid_citations=invalid,
        )
    if valid == 0:
        return not_in_sources(suppressed=True, invalid=invalid)

    if raw.stop_reason == "max_tokens":
        # Cut off mid-answer: a trailing fragment without a valid citation is not shown.
        while len(segments) > 1 and not segments[-1].citations:
            segments.pop()
            failed_only.discard(len(segments))
    # A segment whose citations all failed is unverified text: drop it from the displayed answer.
    segments = [seg for i, seg in enumerate(segments) if i not in failed_only]
    # BUG-028: dropping a failed block (or a cut-off reply) can leave an uncited lead-in such as
    # "It works by" at the end. Trim trailing uncited text that doesn't finish a sentence; cited
    # text is never trimmed, and at least one segment always remains.
    while (
        len(segments) > 1 and not segments[-1].citations and not _ends_sentence(segments[-1].text)
    ):
        segments.pop()

    total = sum(len(seg.text.strip()) for seg in segments)
    uncited = sum(len(seg.text.strip()) for seg in segments if not seg.citations)
    return TutorAnswer(
        segments=segments,
        grounded=True,
        partial=total > 0 and uncited / total > PARTIAL_THRESHOLD,
        suppressed=False,
        valid_citations=valid,
        invalid_citations=invalid,
    )
