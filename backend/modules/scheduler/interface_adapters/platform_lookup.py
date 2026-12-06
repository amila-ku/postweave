"""SQLAlchemy adapter resolving ``channel_id`` to its ``platform`` — Layer 3.

The channels module owns the ``ChannelORM`` table; the scheduler reads from
it via this narrow port (and only the ``id`` + ``platform`` columns) to
avoid pulling in the full channels read model. If/when the channels module
grows a cross-module API for this, swap the implementation.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from modules.channels.shared.frameworks.orm_models import ChannelORM

from ..use_cases.ports import ChannelPlatformLookupPort


class SQLAlchemyChannelPlatformLookup(ChannelPlatformLookupPort):
    """Read-only platform lookup over the ``channels`` table."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind the adapter to an async SQLAlchemy session."""
        self._session = session

    async def get_platform(self, channel_id: UUID) -> str | None:
        """Return the ``platform`` for ``channel_id``, ignoring soft-deleted rows."""
        stmt = select(ChannelORM.platform).where(
            ChannelORM.id == channel_id,
            ChannelORM.deleted_at.is_(None),
        )
        result = await self._session.execute(stmt)
        row = result.first()
        return row[0] if row else None
