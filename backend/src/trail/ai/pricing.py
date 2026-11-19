"""Per-model prices for ``app.llm_calls.cost_usd_est`` and the daily spend cap (AI_SPEC §1, §10).

USD per 1M tokens, editable. Embedding price checked 2026-11-19 against
https://developers.openai.com/api/docs/models/text-embedding-3-small ($0.02 / 1M input tokens).
Claude prices checked 2026-11-19 against https://platform.claude.com/docs/en/about-claude/pricing
(Haiku 5.5 $0.10 in / $0.50 out for prompts up to 100k tokens; Sonnet 5.5 $2 / $10).
"""

from __future__ import annotations

from decimal import Decimal

# model -> (input USD per 1M tokens, output USD per 1M tokens)
PRICES: dict[str, tuple[Decimal, Decimal]] = {
    "text-embedding-3-small": (Decimal("0.02"), Decimal("0")),
    "text-embedding-3-large": (Decimal("0.13"), Decimal("0")),
    "fake-embedding": (Decimal("0"), Decimal("0")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
    "claude-sonnet-5-5": (Decimal("2"), Decimal("10")),
    "fake-llm": (Decimal("0"), Decimal("0")),
}

_PER_TOKEN_SCALE = Decimal(1_000_000)
_QUANT = Decimal("0.000001")  # matches Numeric(10, 6)


# Conservative price for a model id we cannot resolve (the most expensive listed tier), so the
# daily budget can never be bypassed by an unknown id (a dated snapshot, an alias).
FALLBACK_PRICE: tuple[Decimal, Decimal] = (Decimal("2"), Decimal("10"))


def resolve_price(model: str) -> tuple[Decimal, Decimal] | None:
    """Exact id, else the longest listed id that prefixes it (dated snapshots such as
    ``claude-sonnet-5-5-20261101``)."""
    if model in PRICES:
        return PRICES[model]
    for known in sorted(PRICES, key=len, reverse=True):
        if model.startswith(known):
            return PRICES[known]
    return None


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int = 0) -> Decimal | None:
    """Estimated cost, or ``None`` for a model with no listed price (never guessed)."""
    price = resolve_price(model)
    if price is None:
        return None
    in_price, out_price = price
    cost = (Decimal(input_tokens) * in_price + Decimal(output_tokens) * out_price) / (
        _PER_TOKEN_SCALE
    )
    return cost.quantize(_QUANT)


def estimate_embedding_cost_usd(model: str, input_tokens: int) -> Decimal | None:
    return estimate_cost_usd(model, input_tokens, 0)


def estimate_cost_or_fallback(model: str, input_tokens: int, output_tokens: int = 0) -> Decimal:
    """Like :func:`estimate_cost_usd`, but an unknown model is priced at ``FALLBACK_PRICE``."""
    known = estimate_cost_usd(model, input_tokens, output_tokens)
    if known is not None:
        return known
    in_price, out_price = FALLBACK_PRICE
    cost = (
        Decimal(input_tokens) * in_price + Decimal(output_tokens) * out_price
    ) / _PER_TOKEN_SCALE
    return cost.quantize(_QUANT)
