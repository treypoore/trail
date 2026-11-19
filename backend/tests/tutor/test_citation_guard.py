"""validate_citations (AI_SPEC §7.3) with handcrafted model responses. No DB, no network."""

from __future__ import annotations

import uuid

from trail.ai.guards import (
    NOT_IN_SOURCES_TEXT,
    REFUSAL_SENTENCE,
    validate_citations,
)
from trail.ai.providers.base import GroundedRaw, RawCitation, RawTextBlock
from trail.ai.retrieval import Retrieved

USER = uuid.uuid4()
TEXT_A = "Cats sleep a lot. They nap in sunny spots for most of the day."
TEXT_B = "Granite is an igneous rock. It forms from slowly cooling magma."


def _item(text: str, rank: int, *, user: uuid.UUID | None = USER) -> Retrieved:
    return Retrieved(
        chunk_id=uuid.uuid4(),
        source_id=uuid.uuid4(),
        source_title=f"Source {rank}",
        ordinal=0,
        text=text,
        score=1.0 / rank,
        rank=rank,
        cosine=0.5,
        user_id=user,
    )


def _raw(*blocks: RawTextBlock) -> GroundedRaw:
    return GroundedRaw(
        blocks=list(blocks),
        model="m",
        input_tokens=1,
        output_tokens=1,
        cache_read_tokens=0,
        latency_ms=1,
        stop_reason="end_turn",
    )


def _cite(item: Retrieved, index: int, quote: str | None = None) -> RawCitation:
    return RawCitation(
        search_result_index=index, source=f"chunk:{item.chunk_id}", cited_text=quote or item.text
    )


def test_valid_citations_numbered_by_first_appearance() -> None:
    a, b = _item(TEXT_A, 1), _item(TEXT_B, 2)
    raw = _raw(
        RawTextBlock(
            "Granite forms from magma. ", [_cite(b, 1, "It forms from slowly cooling magma.")]
        ),
        RawTextBlock("Cats nap a lot. ", [_cite(a, 0, "Cats sleep a lot.")]),
        RawTextBlock("Granite again.", [_cite(b, 1)]),
    )
    out = validate_citations(raw, [a, b], USER)
    assert out.grounded
    assert not out.suppressed
    assert not out.partial
    assert [c.n for s in out.segments for c in s.citations] == [1, 2, 1]
    assert out.segments[0].citations[0].chunk_id == b.chunk_id
    assert (out.valid_citations, out.invalid_citations) == (3, 0)


def test_invalid_uuid_and_foreign_chunk_are_dropped() -> None:
    a = _item(TEXT_A, 1)
    foreign = _item(TEXT_B, 9)  # not in the retrieved set
    raw = _raw(
        RawTextBlock("Cats sleep.", [_cite(a, 0, "Cats sleep a lot.")]),
        RawTextBlock("Forged uuid.", [RawCitation(0, "chunk:not-a-uuid", "Cats sleep a lot.")]),
        RawTextBlock("Foreign chunk.", [RawCitation(0, f"chunk:{foreign.chunk_id}", TEXT_B)]),
        RawTextBlock("No prefix.", [RawCitation(0, str(a.chunk_id), "Cats sleep a lot.")]),
    )
    out = validate_citations(raw, [a], USER)
    assert out.grounded
    assert (out.valid_citations, out.invalid_citations) == (1, 3)
    # W4: segments whose citations ALL failed are dropped from the displayed answer.
    assert [s.text for s in out.segments] == ["Cats sleep."]
    assert [len(s.citations) for s in out.segments] == [1]


def test_wrong_index_is_rejected_even_with_a_retrieved_uuid() -> None:
    a, b = _item(TEXT_A, 1), _item(TEXT_B, 2)
    raw = _raw(
        RawTextBlock("x", [RawCitation(1, f"chunk:{a.chunk_id}", "Cats sleep a lot.")]),
        RawTextBlock("y", [RawCitation(7, f"chunk:{a.chunk_id}", "Cats sleep a lot.")]),
        RawTextBlock("z", [RawCitation(-1, f"chunk:{a.chunk_id}", "Cats sleep a lot.")]),
    )
    out = validate_citations(raw, [a, b], USER)
    assert out.valid_citations == 0
    assert out.invalid_citations == 3
    assert out.suppressed
    assert not out.grounded


def test_cited_text_must_come_from_the_chunk() -> None:
    a = _item(TEXT_A, 1)
    raw = _raw(RawTextBlock("x", [_cite(a, 0, "Dogs bark loudly at night.")]))
    out = validate_citations(raw, [a], USER)
    assert out.valid_citations == 0
    assert out.suppressed


def test_chunk_owned_by_someone_else_is_rejected() -> None:
    mine = _item(TEXT_A, 1)
    theirs = _item(TEXT_B, 2, user=uuid.uuid4())
    raw = _raw(RawTextBlock("x", [_cite(theirs, 1, "Granite is an igneous rock.")]))
    out = validate_citations(raw, [mine, theirs], USER)
    assert out.valid_citations == 0
    assert out.suppressed


def test_zero_citations_is_replaced_never_shown() -> None:
    """AC5.3: an answer with zero valid citations is never shown."""
    a = _item(TEXT_A, 1)
    out = validate_citations(_raw(RawTextBlock("Cats are mammals that purr.", [])), [a], USER)
    assert out.suppressed
    assert not out.grounded
    assert out.text == NOT_IN_SOURCES_TEXT
    assert "mammals" not in out.text
    assert all(not s.citations for s in out.segments)


def test_empty_answer_is_replaced() -> None:
    out = validate_citations(_raw(), [_item(TEXT_A, 1)], USER)
    assert out.suppressed
    assert out.text == NOT_IN_SOURCES_TEXT


def test_refusal_sentence_is_kept_and_not_suppressed() -> None:
    a = _item(TEXT_A, 1)
    out = validate_citations(_raw(RawTextBlock(REFUSAL_SENTENCE, [])), [a], USER)
    assert out.text == REFUSAL_SENTENCE
    assert not out.grounded
    assert not out.suppressed
    assert not out.partial


def test_refusal_with_stray_citation_stays_a_plain_refusal() -> None:
    a = _item(TEXT_A, 1)
    out = validate_citations(
        _raw(RawTextBlock(REFUSAL_SENTENCE, [_cite(a, 0, "Cats sleep a lot.")])), [a], USER
    )
    assert out.text == REFUSAL_SENTENCE
    assert not out.grounded
    assert all(not s.citations for s in out.segments)


def test_partial_flag_over_30_percent_uncited() -> None:
    a = _item(TEXT_A, 1)
    cited = RawTextBlock("Cats sleep a lot.", [_cite(a, 0, "Cats sleep a lot.")])
    long_uncited = RawTextBlock(" And here is a long claim with no citation at all, truly.", [])
    out = validate_citations(_raw(cited, long_uncited), [a], USER)
    assert out.grounded
    assert out.partial
    short_uncited = RawTextBlock(" Ok.", [])
    big_cited = RawTextBlock(
        "Cats nap in sunny spots for most of the day, which is a lot of napping.",
        [_cite(a, 0, "They nap in sunny spots for most of the day.")],
    )
    assert not validate_citations(_raw(big_cited, short_uncited), [a], USER).partial


def test_failed_citation_segment_is_dropped_but_plain_uncited_text_stays() -> None:
    a = _item(TEXT_A, 1)
    raw = _raw(
        RawTextBlock("Cats sleep a lot.", [_cite(a, 0, "Cats sleep a lot.")]),
        RawTextBlock(" Forged claim here.", [RawCitation(0, f"chunk:{uuid.uuid4()}", TEXT_A)]),
        RawTextBlock(" Plain bridge.", []),
    )
    out = validate_citations(raw, [a], USER)
    assert [s.text for s in out.segments] == ["Cats sleep a lot.", " Plain bridge."]
    assert "Forged" not in out.text


def test_all_citations_failed_replaces_the_answer() -> None:
    a = _item(TEXT_A, 1)
    raw = _raw(RawTextBlock("Only forged.", [RawCitation(0, f"chunk:{uuid.uuid4()}", TEXT_A)]))
    out = validate_citations(raw, [a], USER)
    assert out.suppressed
    assert out.text == NOT_IN_SOURCES_TEXT


def test_max_tokens_drops_trailing_uncited_fragment() -> None:
    a = _item(TEXT_A, 1)
    raw = _raw(
        RawTextBlock("Cats sleep a lot.", [_cite(a, 0, "Cats sleep a lot.")]),
        RawTextBlock(" And then they also", []),
    )
    raw.stop_reason = "max_tokens"
    out = validate_citations(raw, [a], USER)
    assert out.text == "Cats sleep a lot."
    # BUG-028: a dangling uncited fragment is trimmed even when the model ended normally.
    raw.stop_reason = "end_turn"
    assert validate_citations(raw, [a], USER).text == "Cats sleep a lot."


def test_lead_in_left_by_a_dropped_failed_block_is_trimmed() -> None:
    """BUG-028: "It works by" + [block whose citations all fail] must not end the answer."""
    a = _item(TEXT_A, 1)
    raw = _raw(
        RawTextBlock("Cats sleep a lot.", [_cite(a, 0, "Cats sleep a lot.")]),
        RawTextBlock(" They nap because", []),
        RawTextBlock(" of a forged reason.", [RawCitation(0, f"chunk:{uuid.uuid4()}", TEXT_A)]),
    )
    out = validate_citations(raw, [a], USER)
    assert out.text == "Cats sleep a lot."
    assert out.grounded


def test_finished_uncited_sentence_and_cited_fragment_are_kept() -> None:
    a = _item(TEXT_A, 1)
    raw = _raw(
        RawTextBlock("Cats sleep a lot.", [_cite(a, 0, "Cats sleep a lot.")]),
        RawTextBlock(" That is all.", []),
    )
    assert validate_citations(raw, [a], USER).text == "Cats sleep a lot. That is all."
    # Cited text is never trimmed, even without final punctuation.
    cited_only = _raw(RawTextBlock("Cats nap in sunny spots", [_cite(a, 0, "They nap in")]))
    assert validate_citations(cited_only, [a], USER).text == "Cats nap in sunny spots"


def test_chunk_without_a_recorded_owner_is_rejected() -> None:
    a = _item(TEXT_A, 1, user=None)
    out = validate_citations(_raw(RawTextBlock("x", [_cite(a, 0, "Cats sleep a lot.")])), [a], USER)
    assert out.valid_citations == 0
    assert out.suppressed
