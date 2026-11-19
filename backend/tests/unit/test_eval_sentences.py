"""The eval's E5 sentence splitter skips label-only fragments (list labels make no claim)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

EVALS = Path(__file__).resolve().parents[3] / "evals"
sys.path.insert(0, str(EVALS))

from run_evals import sentences_with_evidence  # noqa: E402


def _seg(text: str, cited: list[str]) -> SimpleNamespace:
    return SimpleNamespace(text=text, citations=[SimpleNamespace(cited_text=c) for c in cited])


def test_label_fragments_are_skipped_and_claims_kept() -> None:
    segs = [
        _seg("- **Spacing:**", []),
        _seg("- **Desirable difficulty:**\n", []),
        _seg("Spaced reviews slow the decay of memory. It helps a lot.", ["Spaced reviews slow."]),
        _seg("Short claim.", ["x"]),
    ]
    out = sentences_with_evidence(segs)
    assert [s for s, _ in out] == [
        "Spaced reviews slow the decay of memory.",
        "It helps a lot.",
        "Short claim.",
    ]
    assert out[0][1] == ["Spaced reviews slow."]
