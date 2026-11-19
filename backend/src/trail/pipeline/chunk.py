"""Token-aware chunking (AI_SPEC §2, component A1).

``chunk_text`` splits cleaned source text into overlapping chunks sized in ``cl100k_base``
tokens (target 450, min 120, max 600, about 70 tokens of overlap from the end of the previous
chunk). Boundaries prefer a paragraph break, then a sentence end
(``[.!?]["')\\]]?\\s``), then a word boundary, and only as a last resort a hard cut.

Invariant (tested): ``text[span.char_start:span.char_end] == span.text`` for every span, so the
UI can show a chunk in the context of the cleaned ``raw_text``. Spans never start or end in
whitespace.

Tokenizer: a bundled copy of the ``cl100k_base`` BPE file is used when present (see
:func:`bundled_bpe_path`): ``<bundle root>/tiktoken_cache/<sha1 of the BPE URL>``, produced by
``backend/scripts/seed_tiktoken_cache.py`` and copied into the Lambda bundle, so a cold start
needs no download. Otherwise ``tiktoken`` downloads the file on first use and caches it in
``$TIKTOKEN_CACHE_DIR`` (falls back to ``$DATA_GYM_CACHE_DIR``, then ``<tmp>/data-gym-cache``).
If the encoding cannot be loaded at all (no network, no cache), a regex approximation is used and
a warning is logged: token counts only size chunks, so an approximation is acceptable (AI_SPEC §2).
See https://github.com/openai/tiktoken (``tiktoken/load.py``: ``read_file_cached``).
"""

from __future__ import annotations

import base64
import bisect
import hashlib
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import structlog

log = structlog.stdlib.get_logger("trail.pipeline.chunk")

TARGET_TOKENS = 450
MIN_TOKENS = 120
MAX_TOKENS = 600
OVERLAP_TOKENS = 70
# Acceptable overlap window when snapping the overlap start to a sentence start.
OVERLAP_MIN_TOKENS = 35
OVERLAP_MAX_TOKENS = 105
# A paragraph break is preferred over the sentence boundary at the end of a full chunk only if
# the chunk cut at that paragraph keeps at least this many tokens.
PARAGRAPH_CUT_MIN_TOKENS = int(TARGET_TOKENS * 0.6)
MAX_SOURCE_CHARS = 200_000

_PARAGRAPH_BREAK = re.compile(r"\n[ \t\r\f\v]*\n\s*")
_SENTENCE_END = re.compile(r"[.!?][\"')\]]?(?=\s)")
# Fallback approximation of cl100k_base: an optional leading space plus a short letter run, a
# short digit run or one punctuation char; any other whitespace char is its own token. Every
# character of the input belongs to exactly one match.
_APPROX_TOKEN = re.compile(r"\s?(?:[^\W\d_]{1,6}|\d{1,3}|[^\w\s]|_)|\s")


class TextTooLargeError(ValueError):
    """Raised when a source exceeds MAX_SOURCE_CHARS (it must be rejected before chunking)."""


@dataclass(frozen=True, slots=True)
class ChunkSpan:
    ord: int
    text: str
    char_start: int
    char_end: int
    token_count: int


class Tokenizer(Protocol):
    name: str

    def token_starts(self, text: str) -> list[int]:
        """Character offset at which each token of ``text`` starts (ascending)."""
        ...

    def count(self, text: str) -> int: ...


class ApproxTokenizer:
    """Regex approximation of cl100k_base, used when tiktoken's BPE file is unavailable."""

    name = "approx"

    def token_starts(self, text: str) -> list[int]:
        return [m.start() for m in _APPROX_TOKEN.finditer(text)]

    def count(self, text: str) -> int:
        return sum(1 for _ in _APPROX_TOKEN.finditer(text))


class TiktokenTokenizer:
    name = "cl100k_base"

    def __init__(self, encoding: object) -> None:
        self._enc = encoding

    def _encode(self, text: str) -> list[int]:
        # disallowed_special=() treats "<|endoftext|>" in untrusted source text as plain text
        # instead of raising.
        return self._enc.encode(text, disallowed_special=())  # type: ignore[attr-defined,no-any-return]

    def token_starts(self, text: str) -> list[int]:
        tokens = self._encode(text)
        decoded, offsets = self._enc.decode_with_offsets(tokens)  # type: ignore[attr-defined]
        if decoded != text:  # pragma: no cover - only for strings that do not round-trip
            return ApproxTokenizer().token_starts(text)
        return list(offsets)

    def count(self, text: str) -> int:
        return len(self._encode(text))


CL100K_BPE_URL = "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"
CL100K_BPE_SHA256 = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
# tiktoken names its cache file after the SHA-1 of the URL.
CL100K_CACHE_NAME = hashlib.sha1(CL100K_BPE_URL.encode()).hexdigest()
# Copied from tiktoken_ext.openai_public.cl100k_base (a test checks they still match).
CL100K_PAT = (
    r"""'(?i:[sdmt]|ll|ve|re)|[^\r\n\p{L}\p{N}]?+\p{L}++|\p{N}{1,3}+| ?[^\s\p{L}\p{N}]++[\r\n]*+"""
    r"""|\s++$|\s*[\r\n]|\s+(?!\S)|\s"""
)
CL100K_SPECIAL_TOKENS = {
    "<|endoftext|>": 100257,
    "<|fim_prefix|>": 100258,
    "<|fim_middle|>": 100259,
    "<|fim_suffix|>": 100260,
    "<|endofprompt|>": 100276,
}


def bundled_bpe_path() -> Path | None:
    """The bundled BPE file, if present: next to the ``trail`` package (the Lambda bundle root,
    or ``backend/src`` in a checkout) or one level up (``backend/``)."""
    package_parent = Path(__file__).resolve().parents[2]
    for root in (package_parent, package_parent.parent):
        candidate = root / "tiktoken_cache" / CL100K_CACHE_NAME
        if candidate.is_file():
            return candidate
    return None


def load_bundled_encoding(path: Path) -> object:
    """Build the cl100k_base Encoding from a local BPE file, verifying its SHA-256."""
    import tiktoken

    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != CL100K_BPE_SHA256:
        raise ValueError("bundled cl100k_base file failed its hash check")
    ranks = {
        base64.b64decode(token): int(rank)
        for token, rank in (line.split() for line in data.splitlines() if line)
    }
    return tiktoken.Encoding(
        name="cl100k_base",
        pat_str=CL100K_PAT,
        mergeable_ranks=ranks,
        special_tokens=CL100K_SPECIAL_TOKENS,
    )


@lru_cache(maxsize=1)
def get_tokenizer() -> Tokenizer:
    """cl100k_base via tiktoken (bundled file first), or the regex approximation."""
    bundled = bundled_bpe_path()
    if bundled is not None:
        try:
            return TiktokenTokenizer(load_bundled_encoding(bundled))
        except Exception as exc:
            log.warning("tiktoken_bundled_file_unusable", error_type=type(exc).__name__)
    try:
        import tiktoken

        return TiktokenTokenizer(tiktoken.get_encoding("cl100k_base"))
    except Exception as exc:  # network/cache failure: degrade, never crash ingestion
        log.warning("tiktoken_unavailable_using_approx", error_type=type(exc).__name__)
        return ApproxTokenizer()


def count_tokens(text: str) -> int:
    return get_tokenizer().count(text)


@dataclass(frozen=True, slots=True)
class _Unit:
    start: int
    end: int
    para_end: bool  # a paragraph break follows this unit


class _Counter:
    """Counts tokens in ``text[a:b]`` from one encoding of the whole text (via bisect)."""

    def __init__(self, starts: list[int]) -> None:
        self._starts = starts

    def between(self, a: int, b: int) -> int:
        return bisect.bisect_left(self._starts, b) - bisect.bisect_left(self._starts, a)

    def first_index_at_or_after(self, pos: int) -> int:
        return bisect.bisect_left(self._starts, pos)

    def start_of(self, idx: int) -> int:
        return self._starts[idx]

    def __len__(self) -> int:
        return len(self._starts)


def _trim(text: str, a: int, b: int) -> tuple[int, int]:
    while a < b and text[a].isspace():
        a += 1
    while b > a and text[b - 1].isspace():
        b -= 1
    return a, b


def _is_joiner(ch: str) -> bool:
    """True for chars that must not begin a piece (combining marks, ZWJ, variation selectors)."""
    return (
        unicodedata.combining(ch) != 0
        or ch in "‍‌"
        or "︀" <= ch <= "️"
        or unicodedata.category(ch) in ("Mn", "Me")
    )


def _sentence_units(text: str, a: int, b: int, para_end: bool) -> list[_Unit]:
    units: list[_Unit] = []
    pos = a
    for m in _SENTENCE_END.finditer(text, a, b):
        s, e = _trim(text, pos, m.end())
        if s < e:
            units.append(_Unit(s, e, False))
        pos = m.end()
    s, e = _trim(text, pos, b)
    if s < e:
        units.append(_Unit(s, e, False))
    if units and para_end:
        last = units[-1]
        units[-1] = _Unit(last.start, last.end, True)
    return units


def _hard_cut(text: str, unit: _Unit, counter: _Counter) -> list[_Unit]:
    """Split a unit longer than TARGET_TOKENS at word boundaries (or hard, if it has none)."""
    pieces: list[_Unit] = []
    a, end = unit.start, unit.end
    while counter.between(a, end) > TARGET_TOKENS:
        cut = counter.start_of(counter.first_index_at_or_after(a) + TARGET_TOKENS)
        # Prefer the last whitespace inside the piece, so words stay whole.
        ws = max(text.rfind(" ", a, cut), text.rfind("\n", a, cut), text.rfind("\t", a, cut))
        if ws > a:
            cut = ws
        else:
            while cut > a + 1 and _is_joiner(text[cut]):
                cut -= 1
        s, e = _trim(text, a, cut)
        if s < e:
            pieces.append(_Unit(s, e, False))
        a, _ = _trim(text, cut, end)
    s, e = _trim(text, a, end)
    if s < e:
        pieces.append(_Unit(s, e, unit.para_end))
    return pieces


def _units(text: str, counter: _Counter) -> list[_Unit]:
    units: list[_Unit] = []
    pos = 0
    for m in _PARAGRAPH_BREAK.finditer(text):
        units.extend(_sentence_units(text, pos, m.start(), para_end=True))
        pos = m.end()
    units.extend(_sentence_units(text, pos, len(text), para_end=False))
    out: list[_Unit] = []
    for u in units:
        if counter.between(u.start, u.end) > TARGET_TOKENS:
            out.extend(_hard_cut(text, u, counter))
        else:
            out.append(u)
    return out


def _overlap_start(
    text: str, prev_start: int, prev_end: int, units: list[_Unit], counter: _Counter
) -> int | None:
    """Where the next chunk starts inside the previous one (about OVERLAP_TOKENS back)."""
    best: tuple[int, int] | None = None  # (distance from target, position)
    for u in units:
        if prev_start < u.start < prev_end:
            n = counter.between(u.start, prev_end)
            if OVERLAP_MIN_TOKENS <= n <= OVERLAP_MAX_TOKENS:
                d = abs(n - OVERLAP_TOKENS)
                if best is None or d < best[0]:
                    best = (d, u.start)
    if best is not None:
        return best[1]
    # No sentence start in range: take ~OVERLAP_TOKENS tokens back, snapped to a word start.
    end_idx = counter.first_index_at_or_after(prev_end)
    start_idx = max(counter.first_index_at_or_after(prev_start), end_idx - OVERLAP_TOKENS)
    if start_idx >= end_idx:
        return None
    pos = counter.start_of(start_idx)
    if pos > prev_start and not text[pos - 1].isspace():
        while pos < prev_end and not text[pos].isspace():
            pos += 1
    pos, _ = _trim(text, pos, prev_end)
    if pos <= prev_start or pos >= prev_end:
        return None
    return pos


def chunk_text(text: str, *, tokenizer: Tokenizer | None = None) -> list[ChunkSpan]:
    """Split ``text`` into ordered, overlapping chunks per AI_SPEC §2.

    Returns ``[]`` for empty or whitespace-only text. Raises ``TextTooLargeError`` above
    MAX_SOURCE_CHARS (the pipeline rejects such sources before this step).
    """
    if len(text) > MAX_SOURCE_CHARS:
        raise TextTooLargeError(f"source has {len(text)} chars; max is {MAX_SOURCE_CHARS}")
    if not text.strip():
        return []
    tok = tokenizer or get_tokenizer()
    counter = _Counter(tok.token_starts(text))
    units = _units(text, counter)
    if not units:
        return []

    bounds: list[tuple[int, int]] = []
    i = 0
    n = len(units)
    while i < n:
        start = units[i].start
        if bounds:
            ov = _overlap_start(text, bounds[-1][0], bounds[-1][1], units, counter)
            if ov is not None:
                start = ov
        j = i + 1
        while j < n:
            with_next = counter.between(start, units[j].end)
            current = counter.between(start, units[j - 1].end)
            if with_next <= TARGET_TOKENS or (current < MIN_TOKENS and with_next <= MAX_TOKENS):
                j += 1
            else:
                break
        if j < n:
            # The chunk is full. Prefer the latest paragraph break that keeps it big enough.
            for m in range(j - 1, i, -1):
                if units[m - 1].para_end and (
                    counter.between(start, units[m - 1].end) >= PARAGRAPH_CUT_MIN_TOKENS
                ):
                    j = m
                    break
        bounds.append((start, units[j - 1].end))
        i = j

    # Fold a too-small tail into the previous chunk when the result still fits.
    if len(bounds) >= 2:
        last_start, last_end = bounds[-1]
        prev_start, _ = bounds[-2]
        if (
            counter.between(last_start, last_end) < MIN_TOKENS
            and counter.between(prev_start, last_end) <= MAX_TOKENS
        ):
            bounds[-2:] = [(prev_start, last_end)]

    return [
        ChunkSpan(ord=k, text=text[a:b], char_start=a, char_end=b, token_count=tok.count(text[a:b]))
        for k, (a, b) in enumerate(bounds)
    ]
