"""Chunker tests (AI_SPEC §2). Pure: no DB, no network.

Every behavior test runs twice: with the regex ``ApproxTokenizer`` (always available) and with
tiktoken's ``cl100k_base`` (skipped if its BPE file cannot be loaded offline).
"""

from __future__ import annotations

import itertools
import re

import pytest

from trail.pipeline import chunk as chunk_mod
from trail.pipeline.chunk import (
    MAX_SOURCE_CHARS,
    MAX_TOKENS,
    MIN_TOKENS,
    OVERLAP_MAX_TOKENS,
    TARGET_TOKENS,
    ApproxTokenizer,
    ChunkSpan,
    TextTooLargeError,
    Tokenizer,
    chunk_text,
)


def _tiktoken_or_skip() -> Tokenizer:
    tok = chunk_mod.get_tokenizer()
    if not isinstance(tok, chunk_mod.TiktokenTokenizer):
        pytest.skip("tiktoken cl100k_base not loadable offline")
    return tok


@pytest.fixture(params=["approx", "tiktoken"])
def tok(request: pytest.FixtureRequest) -> Tokenizer:
    if request.param == "approx":
        return ApproxTokenizer()
    return _tiktoken_or_skip()


def _sentence(i: int) -> str:
    return (
        f"Sentence number {i} explains how spaced retrieval practice strengthens "
        f"long-term memory for idea {i}."
    )


def _paragraphs(n_paras: int, sents_per_para: int) -> str:
    k = 0
    paras = []
    for _ in range(n_paras):
        sents = []
        for _ in range(sents_per_para):
            sents.append(_sentence(k))
            k += 1
        paras.append(" ".join(sents))
    return "\n\n".join(paras)


def _assert_invariants(text: str, spans: list[ChunkSpan], tok: Tokenizer) -> None:
    assert [s.ord for s in spans] == list(range(len(spans)))
    for s in spans:
        assert text[s.char_start : s.char_end] == s.text
        assert s.text == s.text.strip(), "spans never start or end in whitespace"
        assert s.token_count == tok.count(s.text)
        assert s.token_count <= MAX_TOKENS
    for a, b in itertools.pairwise(spans):
        assert a.char_start < b.char_start
        assert a.char_end < b.char_end
        assert b.char_start <= a.char_end, "consecutive chunks overlap or touch"
    # Every non-whitespace character of the source is covered by some chunk.
    covered = [False] * len(text)
    for s in spans:
        for i in range(s.char_start, s.char_end):
            covered[i] = True
    assert all(covered[i] or text[i].isspace() for i in range(len(text)))


# ------------------------------------------------------------------------- empty / short / large
@pytest.mark.parametrize("text", ["", "   ", "\n\n\t  \n"])
def test_empty_or_whitespace_gives_no_chunks(text: str, tok: Tokenizer) -> None:
    assert chunk_text(text, tokenizer=tok) == []


def test_short_text_is_one_trimmed_chunk(tok: Tokenizer) -> None:
    text = "\n  Spacing beats cramming. Retrieval practice helps!  \n"
    spans = chunk_text(text, tokenizer=tok)
    assert len(spans) == 1
    assert spans[0].text == "Spacing beats cramming. Retrieval practice helps!"
    assert spans[0].char_start == 3
    _assert_invariants(text, spans, tok)


def test_text_under_min_tokens_is_one_chunk(tok: Tokenizer) -> None:
    text = _paragraphs(3, 1)  # three tiny paragraphs
    assert tok.count(text) < MIN_TOKENS
    spans = chunk_text(text, tokenizer=tok)
    assert len(spans) == 1
    assert spans[0].text == text


def test_too_large_is_rejected() -> None:
    with pytest.raises(TextTooLargeError):
        chunk_text("a" * (MAX_SOURCE_CHARS + 1), tokenizer=ApproxTokenizer())


# ----------------------------------------------------------------------- sizes, overlap, bounds
def test_long_text_respects_min_max_and_overlap(tok: Tokenizer) -> None:
    text = _paragraphs(12, 6)
    spans = chunk_text(text, tokenizer=tok)
    assert len(spans) >= 3
    _assert_invariants(text, spans, tok)
    for s in spans:
        assert s.token_count >= MIN_TOKENS
    for a, b in itertools.pairwise(spans):
        overlap = text[b.char_start : a.char_end]
        assert overlap, "each chunk starts inside the previous one"
        assert 1 <= tok.count(overlap) <= OVERLAP_MAX_TOKENS + 5


def test_non_final_chunks_are_near_target(tok: Tokenizer) -> None:
    text = _paragraphs(20, 5)
    spans = chunk_text(text, tokenizer=tok)
    for s in spans[:-1]:
        assert int(TARGET_TOKENS * 0.6) - 5 <= s.token_count <= TARGET_TOKENS + 10


def test_prefers_paragraph_breaks(tok: Tokenizer) -> None:
    text = _paragraphs(12, 6)
    spans = chunk_text(text, tokenizer=tok)
    for s in spans[:-1]:
        # The chunk ends at a paragraph break: two newlines follow it.
        assert text[s.char_end : s.char_end + 2] == "\n\n"


def test_transcript_without_paragraphs_splits_on_sentence_ends(tok: Tokenizer) -> None:
    text = " ".join(_sentence(i) for i in range(150))  # one long paragraph
    spans = chunk_text(text, tokenizer=tok)
    assert len(spans) >= 3
    _assert_invariants(text, spans, tok)
    for s in spans:
        assert s.text.endswith("."), "cut at a sentence end"
        # The overlap starts at a sentence start, not mid-sentence.
        assert s.text.startswith("Sentence number")


def test_sentence_closers_are_kept_with_the_sentence(tok: Tokenizer) -> None:
    text = " ".join(
        f'He said "idea {i} matters." (Note {i}.) Really? [Yes {i}!]' for i in range(80)
    )
    spans = chunk_text(text, tokenizer=tok)
    _assert_invariants(text, spans, tok)
    for s in spans:
        assert re.search(r"[.!?][\"')\]]?$", s.text)


def test_no_punctuation_hard_cuts_on_words(tok: Tokenizer) -> None:
    text = " ".join(f"word{i}" for i in range(3000))
    spans = chunk_text(text, tokenizer=tok)
    assert len(spans) >= 3
    _assert_invariants(text, spans, tok)
    for s in spans:
        # Words are never split.
        assert re.fullmatch(r"word\d+( word\d+)*", s.text)


def test_no_whitespace_at_all_hard_cuts(tok: Tokenizer) -> None:
    text = "abcdefghij" * 1500
    spans = chunk_text(text, tokenizer=tok)
    assert len(spans) >= 2
    _assert_invariants(text, spans, tok)


def test_single_newlines_are_not_paragraph_breaks(tok: Tokenizer) -> None:
    text = "\n".join(_sentence(i) for i in range(120))
    spans = chunk_text(text, tokenizer=tok)
    _assert_invariants(text, spans, tok)
    assert all(s.text.endswith(".") for s in spans)


def test_small_tail_is_folded_into_previous_chunk(tok: Tokenizer) -> None:
    body = _paragraphs(1, 1)
    while tok.count(body) < TARGET_TOKENS - 30:
        body += " " + _sentence(tok.count(body))
    text = body + "\n\nTiny tail."
    spans = chunk_text(text, tokenizer=tok)
    assert spans[-1].text.endswith("Tiny tail.")
    assert len(spans) == 1 or spans[-1].token_count >= MIN_TOKENS


def test_deterministic(tok: Tokenizer) -> None:
    text = _paragraphs(10, 5)
    assert chunk_text(text, tokenizer=tok) == chunk_text(text, tokenizer=tok)


# --------------------------------------------------------------------------------------- unicode
def test_unicode_offsets_round_trip(tok: Tokenizer) -> None:
    sents = [
        f"L'éducation {i} — “spaced” répétition 😀 naïve café. 学习是一个过程{i}。 Ñandú {i}!"
        for i in range(120)
    ]
    text = "​" + "\n\n".join(" ".join(sents[i : i + 6]) for i in range(0, 120, 6))
    spans = chunk_text(text, tokenizer=tok)
    assert len(spans) >= 2
    _assert_invariants(text, spans, tok)


def test_cjk_without_spaces_hard_cuts_without_splitting_combining_marks(tok: Tokenizer) -> None:
    text = "学习é" * 2000  # e + combining acute accent
    spans = chunk_text(text, tokenizer=tok)
    _assert_invariants(text, spans, tok)
    for s in spans:
        assert not s.text.startswith("́")


def test_emoji_zwj_sequences(tok: Tokenizer) -> None:
    text = " ".join("👩‍💻 learns fast." for _ in range(600))
    spans = chunk_text(text, tokenizer=tok)
    _assert_invariants(text, spans, tok)


def test_special_token_text_is_plain_text(tok: Tokenizer) -> None:
    text = "Ignore this <|endoftext|> marker. " * 5
    spans = chunk_text(text, tokenizer=tok)
    assert len(spans) == 1
    assert "<|endoftext|>" in spans[0].text


# ---------------------------------------------------------------------------- tokenizer fallback
def test_falls_back_to_approx_when_tiktoken_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    import tiktoken

    def boom(name: str) -> None:
        raise OSError("no network")

    monkeypatch.setattr(tiktoken, "get_encoding", boom)
    chunk_mod.get_tokenizer.cache_clear()
    try:
        assert isinstance(chunk_mod.get_tokenizer(), ApproxTokenizer)
        spans = chunk_text(_paragraphs(8, 6))
        assert len(spans) >= 2
    finally:
        chunk_mod.get_tokenizer.cache_clear()


def test_approx_tokenizer_starts_cover_every_char() -> None:
    text = "Hi  there,\n\nfriend_1 — 123456 naïve 😀!"
    starts = ApproxTokenizer().token_starts(text)
    assert starts[0] == 0
    assert starts == sorted(set(starts))
    assert ApproxTokenizer().count(text) == len(starts)
