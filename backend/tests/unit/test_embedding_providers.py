"""Embedding providers, factory, pricing and the llm_calls writer. Pure: no DB, no network.

The OpenAI provider is exercised with an injected stub client, so no request ever leaves the
process.
"""

from __future__ import annotations

import math
import uuid
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import httpx
import openai
import pytest

from trail.ai.call_log import EMBED_PROMPT_VERSION, EMBED_PURPOSE, log_llm_call
from trail.ai.pricing import estimate_cost_usd, estimate_embedding_cost_usd
from trail.ai.providers import (
    AIConfigurationError,
    EmbeddingProvider,
    EmbeddingProviderError,
    get_embedding_provider,
)
from trail.ai.providers.fake import FakeEmbeddingProvider
from trail.ai.providers.openai_embed import OpenAIEmbeddingProvider
from trail.config import Settings
from trail.db.models import LlmCall

from ..fakes import FakeEmbeddingProvider as ReexportedFake

FAKE_KEY = "sk-test-not-a-real-key-123"


def _settings(**kw: Any) -> Settings:
    base: dict[str, Any] = {"env": "local", "ai_fake": False, "openai_api_key": ""}
    base.update(kw)
    return Settings(_env_file=None, **base)  # type: ignore[call-arg]


# ------------------------------------------------------------------------------------------ fake
async def test_fake_is_deterministic_unit_norm_1536() -> None:
    p = FakeEmbeddingProvider()
    r1 = await p.embed(["alpha", "beta"])
    r2 = await FakeEmbeddingProvider().embed(["alpha", "beta"])
    assert r1.vectors == r2.vectors
    assert len(r1.vectors[0]) == 1536
    for v in r1.vectors:
        assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-9)
    assert r1.vectors[0] != r1.vectors[1]
    assert r1.input_tokens > 0
    assert p.calls == [["alpha", "beta"]]


def test_fake_accepts_dim_alias_and_is_reexported_from_tests_fakes() -> None:
    p = ReexportedFake(dim=8)
    assert ReexportedFake is FakeEmbeddingProvider
    assert p.dimensions == 8
    assert p.dim == 8
    assert len(p.vector("x")) == 8
    assert isinstance(p, EmbeddingProvider)


# --------------------------------------------------------------------------------------- factory
def test_factory_returns_fake_when_ai_fake() -> None:
    p = get_embedding_provider(_settings(ai_fake=True))
    assert isinstance(p, FakeEmbeddingProvider)
    assert p.dimensions == 1536


def test_factory_returns_fake_in_test_env_even_with_key() -> None:
    p = get_embedding_provider(_settings(env="test", openai_api_key=FAKE_KEY))
    assert isinstance(p, FakeEmbeddingProvider)


def test_factory_without_key_raises_configuration_error() -> None:
    with pytest.raises(AIConfigurationError, match="OPENAI_API_KEY"):
        get_embedding_provider(_settings())


def test_factory_returns_openai_with_settings_model_and_dims() -> None:
    p = get_embedding_provider(
        _settings(openai_api_key=FAKE_KEY, embedding_model="text-embedding-3-small")
    )
    assert isinstance(p, OpenAIEmbeddingProvider)
    assert p.model == "text-embedding-3-small"
    assert p.dimensions == 1536
    assert FAKE_KEY not in repr(p)


# ------------------------------------------------------------------------------ openai (stubbed)
def _resp(texts: list[str], dim: int, *, reverse: bool = False) -> Any:
    data = [SimpleNamespace(index=i, embedding=[float(i)] * dim) for i in range(len(texts))]
    if reverse:
        data.reverse()
    return SimpleNamespace(
        data=data, model="text-embedding-3-small", usage=SimpleNamespace(prompt_tokens=42)
    )


def _status_error(cls: type[openai.APIStatusError], status: int) -> openai.APIStatusError:
    req = httpx.Request("POST", "https://api.openai.com/v1/embeddings")
    resp = httpx.Response(status, request=req, json={"error": {"message": "secret body"}})
    return cls("boom", response=resp, body=None)  # type: ignore[arg-type]


class StubEmbeddings:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def _provider(
    outcomes: list[Any], dim: int = 4, model: str = "text-embedding-3-small"
) -> tuple[OpenAIEmbeddingProvider, StubEmbeddings, list[float]]:
    stub = StubEmbeddings(outcomes)
    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    p = OpenAIEmbeddingProvider(
        api_key=FAKE_KEY,
        model=model,
        dimensions=dim,
        client=SimpleNamespace(embeddings=stub),
        sleep=fake_sleep,
    )
    return p, stub, sleeps


async def test_openai_orders_by_index_and_reports_usage() -> None:
    texts = ["a", "b", "c"]
    p, stub, _ = _provider([_resp(texts, 4, reverse=True)])
    r = await p.embed(texts)
    assert r.vectors == [[0.0] * 4, [1.0] * 4, [2.0] * 4]
    assert r.input_tokens == 42
    assert r.model == "text-embedding-3-small"
    assert stub.calls[0] == {"model": "text-embedding-3-small", "input": texts, "dimensions": 4}


async def test_openai_omits_dimensions_for_non_v3_models() -> None:
    p, stub, _ = _provider([_resp(["a"], 4)], model="text-embedding-ada-002")
    await p.embed(["a"])
    assert "dimensions" not in stub.calls[0]


async def test_openai_empty_input_makes_no_call() -> None:
    p, stub, _ = _provider([])
    r = await p.embed([])
    assert r.vectors == []
    assert stub.calls == []


@pytest.mark.parametrize(
    "error",
    [
        _status_error(openai.RateLimitError, 429),
        _status_error(openai.InternalServerError, 500),
        _status_error(openai.APIStatusError, 503),
        openai.APITimeoutError(request=httpx.Request("POST", "https://x")),
        openai.APIConnectionError(request=httpx.Request("POST", "https://x")),
    ],
)
async def test_openai_retries_transient_errors_then_succeeds(error: Exception) -> None:
    p, stub, sleeps = _provider([error, error, _resp(["a"], 4)])
    r = await p.embed(["a"])
    assert len(r.vectors) == 1
    assert len(stub.calls) == 3
    assert len(sleeps) == 2
    assert all(0 <= s <= 8 for s in sleeps)


async def test_openai_gives_up_after_three_attempts() -> None:
    err = _status_error(openai.RateLimitError, 429)
    p, stub, _ = _provider([err, err, err, _resp(["a"], 4)])
    with pytest.raises(EmbeddingProviderError) as exc_info:
        await p.embed(["a"])
    assert exc_info.value.code == "embed_rate_limited"
    assert exc_info.value.retryable is True
    assert len(stub.calls) == 3
    assert "secret body" not in str(exc_info.value)


@pytest.mark.parametrize(
    ("cls", "status", "code"),
    [
        (openai.BadRequestError, 400, "embed_bad_request"),
        (openai.AuthenticationError, 401, "embed_auth"),
    ],
)
async def test_openai_does_not_retry_client_errors(
    cls: type[openai.APIStatusError], status: int, code: str
) -> None:
    p, stub, sleeps = _provider([_status_error(cls, status)])
    with pytest.raises(EmbeddingProviderError) as exc_info:
        await p.embed(["a"])
    assert exc_info.value.code == code
    assert len(stub.calls) == 1
    assert sleeps == []


async def test_openai_rejects_wrong_dimension_or_count() -> None:
    p, _, _ = _provider([_resp(["a"], 3)], dim=4)
    with pytest.raises(EmbeddingProviderError, match="4-d"):
        await p.embed(["a"])
    p, _, _ = _provider([_resp(["a"], 4)], dim=4)
    with pytest.raises(EmbeddingProviderError) as exc_info:
        await p.embed(["a", "b"])
    assert exc_info.value.code == "embed_bad_response"


async def test_openai_logs_never_contain_key_or_text(capsys: pytest.CaptureFixture[str]) -> None:
    import structlog

    secret_text = "PRIVATE-USER-SOURCE-TEXT"
    err = _status_error(openai.RateLimitError, 429)
    p, _, _ = _provider([err, _resp([secret_text], 4)])
    with structlog.testing.capture_logs() as logs:
        await p.embed([secret_text])
    dumped = repr(logs) + capsys.readouterr().out
    assert logs, "the retry is logged"
    assert secret_text not in dumped
    assert FAKE_KEY not in dumped


# --------------------------------------------------------------------------------------- pricing
def test_embedding_cost_estimate() -> None:
    assert estimate_embedding_cost_usd("text-embedding-3-small", 1_000_000) == Decimal("0.02")
    assert estimate_embedding_cost_usd("text-embedding-3-small", 5_000) == Decimal("0.000100")
    assert estimate_embedding_cost_usd("fake-embedding", 5_000) == Decimal("0")
    assert estimate_cost_usd("unknown-model", 10) is None


# -------------------------------------------------------------------------------------- call_log
class StubSession:
    def __init__(self) -> None:
        self.added: list[Any] = []
        self.flushed = 0

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        self.flushed += 1


async def test_log_llm_call_maps_columns_and_estimates_cost() -> None:
    s = StubSession()
    uid, jid = uuid.uuid4(), uuid.uuid4()
    row = await log_llm_call(
        s,  # type: ignore[arg-type]
        user_id=uid,
        job_id=jid,
        purpose=EMBED_PURPOSE,
        provider="openai",
        model="text-embedding-3-small",
        prompt_version=EMBED_PROMPT_VERSION,
        input_tokens=50_000,
        output_tokens=None,
        latency_ms=120,
        status="ok",
    )
    assert s.added == [row]
    assert s.flushed == 1
    assert isinstance(row, LlmCall)
    assert row.ok is True
    assert row.error is None
    assert row.user_id == uid
    assert row.job_id == jid
    assert row.cost_usd_est == Decimal("0.001000")


async def test_log_llm_call_error_row() -> None:
    s = StubSession()
    row = await log_llm_call(
        s,  # type: ignore[arg-type]
        user_id=None,
        purpose=EMBED_PURPOSE,
        provider="openai",
        model="text-embedding-3-small",
        prompt_version=EMBED_PROMPT_VERSION,
        input_tokens=None,
        output_tokens=None,
        latency_ms=900,
        status="error",
        error_code="embed_rate_limited",
    )
    assert row.ok is False
    assert row.error == "embed_rate_limited"
    assert row.cost_usd_est is None


async def test_log_llm_call_rejects_bad_status() -> None:
    with pytest.raises(ValueError, match="status"):
        await log_llm_call(
            StubSession(),  # type: ignore[arg-type]
            user_id=None,
            purpose="x",
            provider="openai",
            model="m",
            prompt_version="none",
            input_tokens=1,
            output_tokens=0,
            latency_ms=1,
            status="weird",  # type: ignore[arg-type]
        )
