"""Refuse unsafe configuration inside Lambda."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from trail.config import Settings
from trail.main import UnsafeConfigError, create_app


def test_auth_test_mode_is_refused_in_lambda_even_with_env_test() -> None:
    with pytest.raises(ValidationError, match="Lambda"):
        Settings(
            _env_file=None, env="test", auth_test_mode=True, aws_lambda_function_name="trail-api"
        )


def test_env_must_be_prod_in_lambda() -> None:
    with pytest.raises(ValidationError, match="prod"):
        Settings(_env_file=None, env="local", aws_lambda_function_name="trail-api")


def test_prod_in_lambda_is_accepted() -> None:
    s = Settings(_env_file=None, env="prod", aws_lambda_function_name="trail-api")
    assert s.aws_lambda_function_name == "trail-api"


def test_create_app_rechecks_a_hand_built_settings_object() -> None:
    s = Settings.model_construct(
        env="test", auth_test_mode=True, aws_lambda_function_name="trail-api", log_level="INFO"
    )
    with pytest.raises(UnsafeConfigError):
        create_app(s)


def test_prod_app_has_no_docs() -> None:
    from fastapi.testclient import TestClient

    app = create_app(Settings(_env_file=None, env="prod"))
    client = TestClient(app)
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
