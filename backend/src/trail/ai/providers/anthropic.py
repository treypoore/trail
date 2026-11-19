"""Anthropic adapter for structured output (AI_SPEC §1, DECISIONS D16).

Docs checked 2026-11-19 against the pinned SDK (anthropic 2.10.0) and
https://platform.claude.com/docs/en/build-with-claude/structured-outputs :
- structured output is native JSON-schema output: ``output_config={"format": {"type":
  "json_schema", "schema": ...}}``, and the reply text is the JSON document. A forced tool call
  returns 400 on claude-sonnet-5-5, so this deliberately departs from AI_SPEC §1.
- ``anthropic.transform_schema`` rewrites a Pydantic schema into the supported subset (length and
  range limits move into descriptions); Pydantic still enforces them after the call.
- ``temperature`` is never sent. ``output_config.effort="low"`` is used for the fast model.
- The SDK retries 429/5xx and connection errors (``max_retries``); what still fails here becomes
  ``LLMProviderError(retryable=True)``.
"""

from __future__ import annotations

import json
import time
from typing import Any

import anthropic
from pydantic import BaseModel

from trail.ai.providers.base import LLMProviderError, StructuredRaw

SDK_MAX_RETRIES = 2
DEFAULT_TIMEOUT_S = 60.0  # AI_SPEC §1: 60 s per LLM call in the worker


class AnthropicLLMProvider:
    provider_name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str,
        fast_model: str,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        client: Any | None = None,
    ) -> None:
        self._fast_model = fast_model
        self._client = client or anthropic.AsyncAnthropic(
            api_key=api_key, timeout=timeout_s, max_retries=SDK_MAX_RETRIES
        )

    async def structured(
        self,
        *,
        purpose: str,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        schema: type[BaseModel],
        max_tokens: int,
    ) -> StructuredRaw:
        output_config: dict[str, Any] = {
            "format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)}
        }
        if model == self._fast_model:
            output_config["effort"] = "low"
        started = time.monotonic()
        try:
            response = await self._client.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
                output_config=output_config,
            )
        except anthropic.AuthenticationError as exc:
            raise LLMProviderError("llm_auth", "authentication failed") from exc
        except anthropic.PermissionDeniedError as exc:
            raise LLMProviderError("llm_auth", "permission denied") from exc
        except anthropic.RateLimitError as exc:
            raise LLMProviderError("llm_rate_limited", "rate limited", retryable=True) from exc
        except anthropic.APITimeoutError as exc:
            raise LLMProviderError("llm_timeout", "timed out", retryable=True) from exc
        except anthropic.APIConnectionError as exc:
            raise LLMProviderError("llm_unreachable", "connection failed", retryable=True) from exc
        except anthropic.APIStatusError as exc:
            if exc.status_code >= 500 or exc.status_code in (408, 409, 429):
                raise LLMProviderError(
                    "llm_unavailable", f"status {exc.status_code}", retryable=True
                ) from exc
            raise LLMProviderError("llm_bad_request", f"status {exc.status_code}") from exc
        latency_ms = int((time.monotonic() - started) * 1000)

        stop_reason = getattr(response, "stop_reason", None)
        if stop_reason == "refusal":
            raise LLMProviderError("llm_refused", "the model declined this request")
        text = "".join(
            block.text for block in response.content if getattr(block, "type", None) == "text"
        )
        usage = response.usage
        return StructuredRaw(
            data=_parse_object(text),
            raw_text=text,
            model=getattr(response, "model", None) or model,
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
            cache_read_tokens=int(getattr(usage, "cache_read_input_tokens", 0) or 0),
            latency_ms=latency_ms,
            stop_reason=stop_reason,
        )


def _parse_object(text: str) -> dict[str, Any] | None:
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
