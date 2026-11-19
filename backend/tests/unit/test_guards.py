# ruff: noqa: RUF001
from __future__ import annotations

import pytest

from trail.ai.guards import (
    filter_concepts,
    normalize_concept_name,
    normalize_for_match,
    quote_in_chunk,
)
from trail.ai.schemas import ConceptItem, Evidence
from trail.services.concepts import normalize_name

CHUNK = "The “forgetting curve” – first described by Ebbinghaus — shows\n  decay."


def test_normalize_for_match_unifies_quotes_dashes_whitespace_case() -> None:
    assert (
        normalize_for_match(CHUNK)
        == 'the "forgetting curve" - first described by ebbinghaus - shows decay.'
    )


def test_quote_in_chunk_tolerates_quotes_dashes_whitespace() -> None:
    assert quote_in_chunk('the "Forgetting Curve" - first described', CHUNK)
    assert quote_in_chunk("shows decay.", CHUNK)
    assert not quote_in_chunk("shows rapid decay", CHUNK)
    assert not quote_in_chunk("   ", CHUNK)


def test_neutralized_angle_brackets_still_match() -> None:
    assert quote_in_chunk("end ‹/source_text> now", "end </source_text> now")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Desirable Difficulties", "desirable difficulty"),
        ("Spaced Repetition", "spaced repetition"),
        ("  Testing   Effects! ", "testing effect"),
        ("Analysis", "analysis"),
        ("Status", "status"),
        ("Boxes", "box"),
        ("SM-2", "sm-2"),
        ("Leitner system", "leitner system"),
        ("Criteria", "criterion"),
        ("", ""),
    ],
)
def test_normalize_concept_name_and_service_parity(raw: str, expected: str) -> None:
    assert normalize_concept_name(raw) == expected
    assert normalize_name(raw) == expected  # one normalizer for pipeline and rename clashes


def _item(name: str, *evidence: tuple[int, str]) -> ConceptItem:
    return ConceptItem(
        name=name,
        definition="A definition long enough to pass.",
        importance=3,
        evidence=[Evidence(chunk_ref=r, quote=q) for r, q in evidence],
    )


def test_filter_concepts_drops_bad_ref_bad_quote_stoplist_short_name() -> None:
    chunks = ["Spaced repetition schedules reviews over time.", "Interleaving mixes topics."]
    report = filter_concepts(
        [
            _item("Spaced repetition", (0, "schedules reviews over time")),
            _item("Bad ref", (7, "schedules reviews over time")),
            _item("Invented", (0, "this quote is not in the chunk")),
            _item("Wrong chunk", (1, "schedules reviews over time")),
            _item("Summary", (0, "schedules reviews over time")),
            _item("AB", (0, "schedules reviews over time")),
            _item("Mixed", (0, "not there at all really"), (1, "mixes topics")),
        ],
        chunks,
    )
    assert [k.name for k in report.kept] == ["Spaced repetition", "Mixed"]
    assert len(report.kept[1].evidence) == 1
    assert report.kept[1].evidence[0].chunk_ref == 1
    assert report.dropped["bad_chunk_ref"] == 1
    assert report.dropped["quote_not_verbatim"] == 3
    assert report.dropped["no_evidence"] == 3
    assert report.dropped["stoplist"] == 1
    assert report.dropped["short_name"] == 1
