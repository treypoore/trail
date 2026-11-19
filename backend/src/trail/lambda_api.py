"""API Lambda entrypoint: ``trail.lambda_api.handler`` (API Gateway HTTP API, payload v2).

The Mangum adapter (and with it the FastAPI app and the cached Settings, including the Secrets
Manager merge) is built lazily on the first invocation of a cold start, never at import, so
importing this module needs no environment. ``lifespan="off"``: the DB engine is created lazily
on first use and, with ``DB_NULLPOOL=true``, holds no idle connections between invocations.

The CDK route is ``ANY /{proxy+}``/``$default``, so CORS preflights (OPTIONS) reach FastAPI's
CORS middleware; API Gateway has no CORS config of its own (no duplicate headers).
"""

from __future__ import annotations

from typing import Any

from mangum import Mangum

_adapter: Mangum | None = None


def get_adapter() -> Mangum:
    global _adapter
    if _adapter is None:
        from trail.main import create_app

        _adapter = Mangum(create_app(), lifespan="off")
    return _adapter


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    response: dict[str, Any] = get_adapter()(event, context)
    return response
