"""Alembic environment — async-aware, reads URL from settings."""

from __future__ import annotations

import asyncio

# Make backend package importable.
import sys
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.config import settings  # noqa: E402
from core.db import Base  # noqa: E402

# Import every module's ORM models so Base.metadata is populated.
# Keep this list authoritative — adding a new module means adding the import.
from modules.auth.frameworks import orm_models as _auth_orm  # noqa: E402, F401
from modules.channels.shared.frameworks import orm_models as _channels_orm  # noqa: E402, F401
from modules.compose.frameworks import orm_models as _compose_orm  # noqa: E402, F401
from modules.media.frameworks import orm_models as _media_orm  # noqa: E402, F401
from modules.posts.frameworks import orm_models as _posts_orm  # noqa: E402, F401
from modules.workspaces.frameworks import orm_models as _workspaces_orm  # noqa: E402, F401

config = context.config
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations without a live DB connection."""
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:  # type: ignore[no-untyped-def]
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations using an async engine."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section) or {},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
