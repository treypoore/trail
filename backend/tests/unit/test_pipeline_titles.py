"""Default titles for pasted text (pipeline/run.py::_title_from_text)."""

from __future__ import annotations

import pytest

from trail.pipeline.run import _title_from_text


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("---\nkind: note\n---\n\n# Why We Forget\n\nBody", "Why We Forget"),
        ("\n\n> Quoted opening line\nmore", "Quoted opening line"),
        ("***\n- First bullet", "First bullet"),
        ("Plain first line\nsecond", "Plain first line"),
        ("---\n---\n", None),
        ("   \n\n", None),
    ],
)
def test_title_from_text(text: str, title: str | None) -> None:
    assert _title_from_text(text) == title


def test_long_first_line_is_cut_at_a_word() -> None:
    title = _title_from_text("word " * 40)
    assert title is not None
    assert title.endswith("…")
    assert len(title) <= 81
