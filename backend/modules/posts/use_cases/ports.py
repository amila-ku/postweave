"""Abstract output ports for the posts module — Layer 2.

Use cases depend on these ABCs. Concrete SQLAlchemy implementations live
in ``interface_adapters/repositories.py``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from ..entities.post import Post
from ..entities.post_channel import PostChannel


class PostRepository(ABC):
    """Persistence port for :class:`Post` aggregates."""

    @abstractmethod
    async def get_by_id(self, post_id: UUID) -> Post | None:
        """Return the post by id, or ``None`` if missing or soft-deleted.

        The returned :class:`Post` should be reconstructed without its
        :class:`PostChannel` fan-out rows — those are fetched via
        :class:`PostChannelRepository`.
        """

    @abstractmethod
    async def save(self, post: Post) -> None:
        """Insert or update the given post (no commit — caller controls tx)."""

    @abstractmethod
    async def list_by_workspace(
        self,
        workspace_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Post]:
        """Return active (not soft-deleted) posts for the workspace.

        Ordered by ``created_at DESC``.
        """

    @abstractmethod
    async def list_calendar(
        self,
        workspace_id: UUID,
        *,
        start: datetime,
        end: datetime,
    ) -> list[Post]:
        """Return scheduled/published posts overlapping the half-open
        ``[start, end)`` UTC window.

        Args:
            workspace_id: Tenant scope.
            start: Inclusive UTC-aware lower bound.
            end: Exclusive UTC-aware upper bound.
        """

    @abstractmethod
    async def list_queue(
        self,
        workspace_id: UUID,
        *,
        after: datetime,
        limit: int = 20,
    ) -> list[Post]:
        """Return the next ``limit`` scheduled posts strictly after ``after``,
        ordered by ``scheduled_at_utc`` ascending.
        """

    @abstractmethod
    async def list_due(self, *, now: datetime, limit: int = 100) -> list[Post]:
        """Return SCHEDULED posts with ``scheduled_at_utc <= now``.

        Ordered by ``scheduled_at_utc`` ascending. Used by the scheduler
        poller; scoped across all workspaces (admin-level query).
        """


class PostChannelRepository(ABC):
    """Persistence port for :class:`PostChannel` rows."""

    @abstractmethod
    async def get_by_id(self, post_channel_id: UUID) -> PostChannel | None:
        """Return the post-channel row or ``None``."""

    @abstractmethod
    async def get_by_provider_post_id(self, provider_post_id: str) -> PostChannel | None:
        """Return the row for a unified-provider post id (ADR-016), or ``None``."""

    @abstractmethod
    async def list_by_post(self, post_id: UUID) -> list[PostChannel]:
        """Return all fan-out rows for a post (ordered by ``created_at``)."""

    @abstractmethod
    async def save(self, post_channel: PostChannel) -> None:
        """Insert or update the given post-channel row."""

    @abstractmethod
    async def save_many(self, post_channels: list[PostChannel]) -> None:
        """Insert or update many post-channel rows atomically."""

    @abstractmethod
    async def delete_for_post(self, post_id: UUID) -> None:
        """Remove all fan-out rows for a post (used on unschedule)."""
