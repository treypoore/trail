"""pipeline/clean.py: transcript cleanup, normalization and hashing."""

from __future__ import annotations

from trail.pipeline.clean import clean_transcript, content_hash, normalize_text, prepare_text


def test_strips_bracketed_and_leading_timestamps() -> None:
    raw = "[00:01:02] ALICE: So, um, spacing works.\n(1:05) BOB: Right.\n00:02:10 like, yes"
    assert clean_transcript(raw) == "ALICE: So, um, spacing works.\nBOB: Right.\nlike, yes"


def test_strips_srt_style_ranges() -> None:
    assert clean_transcript("00:00:01,000 --> 00:00:04,000\nHello there") == "Hello there"


def test_keeps_speaker_labels_and_filler() -> None:
    assert clean_transcript("HOST: uh, you know, it's   like  that") == (
        "HOST: uh, you know, it's like that"
    )


def test_removes_zero_width_and_normalizes_whitespace() -> None:
    raw = "\ufeffHel\u200blo\u00a0 world\r\n\r\n\r\n\r\nNext\tpara  \n"
    assert normalize_text(raw) == "Hello world\n\nNext para"


def test_idempotent() -> None:
    raw = "[00:00:01] A:  hi\n\n\n\n[00:00:02] B: there\u200d"
    once = clean_transcript(raw)
    assert clean_transcript(once) == once
    assert normalize_text(normalize_text(raw)) == normalize_text(raw)


def test_prepare_text_by_kind() -> None:
    assert prepare_text("transcript", "[00:01] hi") == "hi"
    assert prepare_text("youtube_url", "[00:01] hi") == "hi"
    assert prepare_text("text_note", "[00:01] hi") == "[00:01] hi"


def test_content_hash_is_whitespace_insensitive() -> None:
    assert content_hash("a  b\nc") == content_hash("a b c")
    assert content_hash("a b c") != content_hash("a b d")
    assert len(content_hash("x")) == 64
