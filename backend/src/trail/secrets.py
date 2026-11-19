"""Secrets Manager loader (DEPLOY §3).

When ``AWS_SECRET_ID`` is set, the JSON secret is fetched once per cold start (``get_settings`` is
cached) and its keys are merged over the environment-provided settings. Values are never logged;
errors name the secret id and the failure class only.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from trail.logging import get_logger

log = get_logger("trail.secrets")

# Keys the secret may never set: they gate safety checks or would recurse into the loader.
PROTECTED_KEYS: frozenset[str] = frozenset({"env", "auth_test_mode", "aws_secret_id"})


class SecretsLoadError(RuntimeError):
    """The secret could not be fetched or parsed. The message never contains secret values."""


def _default_client(region: str) -> Any:
    import boto3
    from botocore.config import Config

    return boto3.client(
        "secretsmanager",
        region_name=region,
        config=Config(
            connect_timeout=5, read_timeout=10, retries={"max_attempts": 3, "mode": "standard"}
        ),
    )


def fetch_secret_values(
    secret_id: str,
    region: str,
    *,
    client_factory: Callable[[str], Any] = _default_client,
) -> dict[str, str]:
    """Return the secret's JSON object as ``{lowercase_key: str_value}``."""
    try:
        client = client_factory(region)
        response = client.get_secret_value(SecretId=secret_id)
    except Exception as exc:
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
        raise SecretsLoadError(
            f"could not read secret {secret_id!r}: {type(exc).__name__} {code}".strip()
        ) from None
    raw = response.get("SecretString")
    if not raw:
        raise SecretsLoadError(f"secret {secret_id!r} has no SecretString")
    try:
        data = json.loads(raw)
    except ValueError:
        raise SecretsLoadError(f"secret {secret_id!r} is not valid JSON") from None
    if not isinstance(data, dict):
        raise SecretsLoadError(f"secret {secret_id!r} must be a JSON object")
    values = {str(k).lower(): str(v) for k, v in data.items() if v is not None}
    log.info("secret_loaded", secret_id=secret_id, key_count=len(values))
    return values
