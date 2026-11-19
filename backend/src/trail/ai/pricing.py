"""Per-model prices for ``app.llm_calls.cost_usd_est`` and the daily spend cap (AI_SPEC §1, §10).

USD per 1M tokens, editable. Embedding price checked 2026-11-19 against
https://developers.openai.com/api/docs/models/text-embedding-3-small ($0.02 / 1M input tokens).
Claude prices are added in Phase 3 with the LLM provider (verify against
https://docs.claude.com/en/docs/about-claude/pricing before adding).
"""

from __future__ import annotations

from decimal import Decimal

# model -> (input USD per 1M tokens, output USD per 1M tokens)
PRICES: dict[str, tuple[Decimal, Decimal]] = {
    "text-embedding-3-small": (Decimal("0.02"), Decimal("0")),
    "text-embedding-3-large": (Decimal("0.13"), Decimal("0")),
    "fake-embedding": (Decimal("0"), Decimal("0")),
}

_PER_TOKEN_SCALE = Decimal(1_000_000)
_QUANT = Decimal("0.000001")  # matches Numeric(10, 6)


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int = 0) -> Decimal | None:
    """Estimated cost, or ``None`` for a model with no listed price (never guessed)."""
    price = PRICES.get(model)
    if price is None:
        return None
    in_price, out_price = price
    cost = (Decimal(input_tokens) * in_price + Decimal(output_tokens) * out_price) / (
        _PER_TOKEN_SCALE
    )
    return cost.quantize(_QUANT)


def estimate_embedding_cost_usd(model: str, input_tokens: int) -> Decimal | None:
    return estimate_cost_usd(model, input_tokens, 0)
