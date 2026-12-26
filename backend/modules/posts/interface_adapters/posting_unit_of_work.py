"""SQLAlchemy unit of work for creating and scheduling posts — Layer 3.

Each ``begin()`` opens its own session with :func:`core.db.session_scope`
(commit on success, rollback on error). It deliberately does not use the
per-request ``get_db_session`` dependency: compose runs its tools while
streaming the response, after FastAPI has already closed request-scoped
dependencies, so writes on that session would never be committed.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from core.db import session_scope

from ..use_cases.ports import PostingTx, PostingUnitOfWork
from .directories import SQLAlchemyChannelDirectory, SQLAlchemyWorkspaceDirectory
from .repositories import (
    SQLAlchemyPostChannelRepository,
    SQLAlchemyPostMediaRepository,
    SQLAlchemyPostRepository,
)


class SQLAlchemyPostingUnitOfWork(PostingUnitOfWork):
    """Opens a fresh transaction per :meth:`begin`."""

    @asynccontextmanager
    async def begin(self) -> AsyncIterator[PostingTx]:
        """Yield repositories on one new session; commit on clean exit, roll back otherwise."""
        async with session_scope() as session:
            yield PostingTx(
                posts=SQLAlchemyPostRepository(session),
                post_channels=SQLAlchemyPostChannelRepository(session),
                post_media=SQLAlchemyPostMediaRepository(session),
                channels=SQLAlchemyChannelDirectory(session),
                workspace=SQLAlchemyWorkspaceDirectory(session),
            )
