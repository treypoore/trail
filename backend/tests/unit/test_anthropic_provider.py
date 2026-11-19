"""The Anthropic adapter against a stubbed SDK client (no network)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import pytest

from trail.ai.providers import build_llm
from trail.ai.providers.anthropic import AnthropicLLMProvider
from trail.ai.providers.base import AIConfigurationError, LLMProviderError
from trail.ai.providers.fake import FakeLLMProvider
from trail.ai.schemas import ConceptExtraction
from trail.config import Settings


class StubClient:
    def __init__(self, result: Any = None, error: Exception | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.result, self.error = result, error
        self.messages = SimpleNamespace(create=self._create)

    async def _create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.result


def _message(text: str, stop: str = "end_turn") -> Any:
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        stop_reason=stop,
        model="claude-haiku-5-5",
        usage=SimpleNamespace(input_tokens=11, output_tokens=5, cache_read_input_tokens=2),
    )


async def _call(client: StubClient, model: str = "fast") -> Any:
    provider = AnthropicLLMProvider(api_key="x", fast_model="fast", client=client)
    return await provider.structured(
        purpose="t",
        model=model,
        system="sys",
        messages=[{"role": "user", "content": "hi"}],
        schema=ConceptExtraction,
        max_tokens=100,
    )


async def test_request_shape_and_result() -> None:
    client = StubClient(_message('{"concepts": []}'))
    raw = await _call(client)
    sent = client.calls[0]
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["output_config"]["effort"] == "low"
    assert "tools" not in sent
    assert "tool_choice" not in sent
    assert "temperature" not in sent
    assert sent["model"] == "fast"
    assert raw.data == {"concepts": []}
    assert (raw.input_tokens, raw.output_tokens, raw.cache_read_tokens) == (11, 5, 2)


async def test_no_effort_for_smart_model() -> None:
    client = StubClient(_message("{}"))
    await _call(client, model="smart")
    assert "effort" not in client.calls[0]["output_config"]


async def test_refusal_is_non_retryable() -> None:
    with pytest.raises(LLMProviderError) as err:
        await _call(StubClient(_message("", stop="refusal")))
    assert (err.value.code, err.value.retryable) == ("llm_refused", False)


async def test_max_tokens_returned_for_caller_to_treat_as_invalid() -> None:
    raw = await _call(StubClient(_message('{"concepts": [', stop="max_tokens")))
    assert raw.stop_reason == "max_tokens"
    assert raw.data is None


def _status_error(status: int) -> anthropic.APIStatusError:
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return anthropic.APIStatusError("boom", response=httpx.Response(status, request=req), body=None)


@pytest.mark.parametrize(("status", "retryable"), [(500, True), (529, True), (400, False)])
async def test_status_errors_map_to_retryable(status: int, retryable: bool) -> None:
    with pytest.raises(LLMProviderError) as err:
        await _call(StubClient(error=_status_error(status)))
    assert err.value.retryable is retryable
    assert "boom" not in str(err.value)


def test_build_llm_fake_and_missing_key() -> None:
    assert isinstance(build_llm(Settings(_env_file=None, env="test")), FakeLLMProvider)
    assert isinstance(build_llm(Settings(_env_file=None, ai_fake=True)), FakeLLMProvider)
    with pytest.raises(AIConfigurationError):
        build_llm(Settings(_env_file=None, env="local", ai_fake=False, anthropic_api_key=""))
