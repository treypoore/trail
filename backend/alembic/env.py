"""Alembic environment (async, asyncpg).

URL precedence: ``config.attributes["dburl"]`` (programmatic, tests) > ``-x dburl=...`` (CLI)
> ``Settings.database_url`` (DATABASE_URL). A ready sync connection can also be passed in
``config.attributes["connection"]``.

The ``app`` schema is created before anything else, so the version table can live in it.
Autogenerate only looks at the ``app`` schema (see trail.db.alembic_filters).
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, pool, text
from sqlalchemy.ext.asyncio import create_async_engine

from trail.db import models  # noqa: F401  (registers every table on Base.metadata)
from trail.db.alembic_filters import migration_context_opts
from trail.db.base import APP_SCHEMA, Base
from trail.db.session import NULLPOOL_CONNECT_ARGS

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logging", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)
target_metadata = Base.metadata


def _database_url() -> str:
    url = config.attributes.get("dburl") or context.get_x_argument(as_dictionary=True).get("dburl")
    if url:
        return str(url)
    from trail.config import get_settings

    return get_settings().database_url


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **migration_context_opts(),
    )
    with context.begin_transaction():
        context.execute(f"CREATE SCHEMA IF NOT EXISTS {APP_SCHEMA}")
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {APP_SCHEMA}"))
    connection.commit()
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        transaction_per_migration=False,
        **migration_context_opts(),
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    # NullPool and no statement caches: safe through the Supabase transaction pooler as well.
    engine = create_async_engine(
        _database_url(), poolclass=pool.NullPool, connect_args=dict(NULLPOOL_CONNECT_ARGS)
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await engine.dispose()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        do_run_migrations(connection)
        return
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
