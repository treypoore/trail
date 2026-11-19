"""pipeline/extract.py: trafilatura main text, title, author, and the size rules."""

from __future__ import annotations

import pytest

from trail.pipeline.extract import ExtractError, check_size, extract_article

BODY = "Spaced repetition schedules reviews at growing intervals. " * 12


def _html(body: str) -> str:
    return (
        "<html><head><title>The Forgetting Curve</title>"
        '<meta name="author" content="Ada Lovelace"></head>'
        f"<body><nav>Home | About</nav><article><h1>The Forgetting Curve</h1><p>{body}</p>"
        "</article></body></html>"
    )


def test_extracts_text_title_author() -> None:
    out = extract_article(_html(BODY))
    assert "Spaced repetition" in out.text
    assert len(out.text) >= 300
    assert out.title == "The Forgetting Curve"
    assert out.author == "Ada Lovelace"


def test_short_page_is_extract_empty() -> None:
    with pytest.raises(ExtractError) as err:
        extract_article(_html("Too short."))
    assert err.value.code == "extract_empty"


def test_plain_text_content() -> None:
    out = extract_article(BODY, content_type="text/plain")
    assert out.text.startswith("Spaced repetition")
    assert out.title is None


def test_too_large() -> None:
    with pytest.raises(ExtractError) as err:
        check_size("x" * 200_001)
    assert err.value.code == "too_large"
    check_size("x" * 200_000)
