"""Start a test-mode API + worker for Playwright (``make e2e``): migrate the TEST DB, then serve.

Usage (from backend/; Playwright's webServer runs this):
    ENV=test PYTHONPATH=src uv run --no-sync python scripts/e2e_api.py --port 8001

Hermetic like the pytest suite: settings are built with ``_env_file=None``, so the repo-root
``.env`` (and its DATABASE_URL, which may be the dev DB or Supabase) is never read. The API's
DATABASE_URL is forced to TEST_DATABASE_URL (default: Docker ``trail_test``), and the script
refuses to start unless that database's name contains "test". Auth is test mode
(``AUTH_TEST_MODE``): tokens come from ``scripts/mint_test_token.py`` run with the same
``SUPABASE_URL``, so the issuer matches.

The local job worker runs in the same process (``asyncio.gather`` with ``uvicorn.Server.serve``)
against the same test database, so a created source walks through to ``ready``. AI is forced to
the deterministic fakes (``AI_FAKE``), YouTube fetching is off, and the daily source limit is
high (as is the daily tutor limit), because ``trail_test`` persists across e2e runs.

Process env read: ENV (must be "test"), TEST_DATABASE_URL, SUPABASE_URL, CORS_ORIGINS.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import make_url

from trail.config import Settings

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CORS = "http://localhost:5174,http://127.0.0.1:5174"
E2E_SOURCE_LIMIT = 100_000
E2E_TUTOR_LIMIT = 100_000


class UnsafeE2EConfigError(RuntimeError):
    """The e2e API would run outside test mode or against a non-test database."""


def build_settings(environ: dict[str, str] | None = None) -> Settings:
    environ = dict(os.environ if environ is None else environ)
    if environ.get("ENV") != "test":
        raise UnsafeE2EConfigError("e2e_api refuses to run unless ENV=test")
    base = Settings(_env_file=None, env="test")
    test_url = environ.get("TEST_DATABASE_URL") or base.test_database_url
    db_name = make_url(test_url).database or ""
    if "test" not in db_name:
        raise UnsafeE2EConfigError(f"refusing to use non-test database {db_name!r}")
    return Settings(
        _env_file=None,
        env="test",
        auth_test_mode=True,
        database_url=test_url,
        cors_origins=environ.get("CORS_ORIGINS") or DEFAULT_CORS,
        log_level="WARNING",
        ai_fake=True,
        enable_yt_fetch=False,
        limit_sources_day=E2E_SOURCE_LIMIT,
        limit_tutor_day=E2E_TUTOR_LIMIT,
        queue_backend="postgres",
        database_url_worker="",
    )


def migrate(settings: Settings) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["dburl"] = settings.database_url
    cfg.attributes["configure_logging"] = False
    command.upgrade(cfg, "head")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args(argv)

    try:
        settings = build_settings()
    except UnsafeE2EConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    migrate(settings)
    asyncio.run(serve(settings, args.host, args.port))
    return 0


async def serve(settings: Settings, host: str, port: int) -> None:
    """Run the API and the local worker together; stop both on SIGINT/SIGTERM."""
    import uvicorn

    from trail.logging import configure_logging
    from trail.main import create_app
    from trail.worker import local as worker

    configure_logging(settings.log_level)
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings), host=host, port=port, log_level="warning")
    )
    stop = asyncio.Event()
    deps, engine = worker.build_deps(settings)

    async def run_api() -> None:
        try:
            await server.serve()  # handles SIGINT/SIGTERM itself
        finally:
            stop.set()

    try:
        await asyncio.gather(run_api(), worker.run(stop, deps))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
