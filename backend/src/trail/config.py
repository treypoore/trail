"""Application settings.

Every non-``VITE_`` variable in the repo-root ``.env.example`` is declared here with the same
default, so a clean clone with no ``.env`` still boots (Phase 0, AC0.5). Values are read from
the process environment first, then from the repo-root ``.env`` (resolved from this file's
location, so the working directory does not matter).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/src/trail/config.py -> parents[3] is the repo root.
REPO_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Runtime ---
    env: Literal["local", "test", "prod"] = "local"
    log_level: str = "INFO"
    # Comma-separated; kept as a plain str so pydantic-settings does not try to JSON-decode it.
    cors_origins: str = "http://localhost:5173"

    # --- Database ---
    # DB URLs embed passwords: repr=False keeps them out of repr(settings) and so out of logs and
    # tracebacks, while callers still get a plain str for SQLAlchemy.
    database_url: str = Field(
        default="postgresql+asyncpg://trail:trail@localhost:54329/trail", repr=False
    )
    # Empty = unset: the worker falls back to DATABASE_URL (see worker_database_url).
    database_url_worker: str = Field(default="", repr=False)
    # Empty = unset: migrations fall back to DATABASE_URL (see migrate_database_url). Prefer a
    # direct / session-pooler connection for DDL when the runtime URL is the transaction pooler.
    database_url_migrate: str = Field(default="", repr=False)
    test_database_url: str = Field(
        default="postgresql+asyncpg://trail:trail@localhost:54329/trail_test", repr=False
    )

    # --- Supabase (Auth) ---
    supabase_url: str = "https://YOUR-PROJECT-REF.supabase.co"
    supabase_anon_key: str = ""
    supabase_service_role_key: SecretStr = SecretStr("")
    auth_test_mode: bool = False

    # --- AI providers ---
    anthropic_api_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    llm_model_smart: str = "claude-sonnet-5-5"
    llm_model_fast: str = "claude-haiku-5-5"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536
    ai_fake: bool = False

    # --- AI behavior knobs (AI_SPEC) ---
    canon_merge: float = 0.90
    canon_adjudicate: float = 0.80
    tutor_min_sim: float = 0.30
    goal_sim: float = 0.35

    # --- Limits & budget (AI_SPEC §10) ---
    limit_sources_day: int = 20
    limit_tutor_day: int = 60
    llm_daily_budget_usd: float = 5

    # --- Queue / ingestion ---
    queue_backend: Literal["postgres", "sqs"] = "postgres"
    sqs_queue_url: str = ""
    enable_yt_fetch: bool = True
    # Contact URL in the fetcher's User-Agent ("TrailBot/1.0 (+<url>)", SECURITY §3 rule 6). Some
    # sites (Wikipedia) refuse a bot UA without one. Phase 6 sets it to the app's domain.
    fetch_bot_url: str = "https://trail.invalid/bot"

    # --- AWS (prod only) ---
    aws_region: str = "us-east-2"
    aws_secret_id: str = ""
    db_nullpool: bool = False
    weekly_reports_enabled: bool = False
    # Set by the Lambda runtime itself (never by hand). Non-empty = running in Lambda, where test
    # auth must be impossible and ENV must be "prod".
    aws_lambda_function_name: str = ""

    @model_validator(mode="after")
    def _auth_test_mode_only_in_test(self) -> Self:
        if self.auth_test_mode and self.env != "test":
            raise ValueError("AUTH_TEST_MODE=true is only allowed when ENV=test")
        if self.aws_lambda_function_name:
            if self.auth_test_mode:
                raise ValueError("AUTH_TEST_MODE=true is never allowed inside AWS Lambda")
            if self.env != "prod":
                raise ValueError("ENV must be 'prod' when running inside AWS Lambda")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        """Parsed CORS origins; a "*" entry is dropped (credentialed CORS must be explicit)."""
        origins = [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]
        return [o for o in origins if o != "*"]

    @property
    def worker_database_url(self) -> str:
        """The worker's DB URL, falling back to DATABASE_URL when DATABASE_URL_WORKER is unset."""
        return self.database_url_worker or self.database_url

    @property
    def migrate_database_url(self) -> str:
        """The migration DB URL, falling back to DATABASE_URL when DATABASE_URL_MIGRATE is unset."""
        return self.database_url_migrate or self.database_url


def load_settings() -> Settings:
    """Build Settings from env/.env, then merge Secrets Manager values when AWS_SECRET_ID is set.

    Validation errors are re-raised with field names only (a pydantic error would echo the
    offending value, which may be a secret).
    """
    base = Settings()
    if not base.aws_secret_id:
        return base
    from trail.secrets import PROTECTED_KEYS, SecretsLoadError, fetch_secret_values

    values = fetch_secret_values(base.aws_secret_id, base.aws_region)
    known = set(Settings.model_fields)
    overrides = {k: v for k, v in values.items() if k in known and k not in PROTECTED_KEYS}
    try:
        return Settings(**overrides)
    except ValidationError as exc:
        fields = sorted({str(e["loc"][0]) for e in exc.errors() if e["loc"]})
        raise SecretsLoadError(f"secret has invalid values for: {', '.join(fields)}") from None


@lru_cache
def get_settings() -> Settings:
    return load_settings()
