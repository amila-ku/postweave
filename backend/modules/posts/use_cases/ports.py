"""Abstract output ports for the posts module — Layer 2.

Use cases depend on these ABCs. Concrete SQLAlchemy implementations live
in ``interface_adapters/repositories.py``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ..entities.channel_targeting import TargetChannel
from ..entities.post import Post
from ..entities.post_channel import PostChannel
from ..entities.publish_rules import PostableMedia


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

    @abstractmethod
    async def list_stranded(self, *, stale_before: datetime, limit: int = 100) -> list[PostChannel]:
        """Return PENDING rows of PUBLISHING posts that no job seems to own.

        A row qualifies when its post became PUBLISHING before
        ``stale_before`` and it has no retry due after ``stale_before``: the
        scheduler marked the post but never enqueued (or lost) its job.
        """


class PostMediaRepository(ABC):
    """Persistence port for the post ↔ media link (``post_media``)."""

    @abstractmethod
    async def link(self, post_id: UUID, media_ids: list[UUID]) -> None:
        """Attach media to a post; position is each id's index in ``media_ids``."""


class ChannelDirectory(ABC):
    """Read port: the connected accounts a workspace can post to."""

    @abstractmethod
    async def list_for_workspace(self, workspace_id: UUID) -> list[TargetChannel]:
        """Return the workspace's non-deleted channels, any status."""


class WorkspaceDirectory(ABC):
    """Read port: workspace facts needed to schedule a post."""

    @abstractmethod
    async def get_timezone(self, workspace_id: UUID) -> str:
        """Return the workspace's default IANA timezone (``"UTC"`` if unknown)."""

    @abstractmethod
    async def get_media(self, workspace_id: UUID, media_ids: list[UUID]) -> list[PostableMedia]:
        """Return the non-deleted assets among ``media_ids`` owned by the workspace."""


@dataclass
class PostingTx:
    """Repositories that share one database transaction."""

    posts: PostRepository
    post_channels: PostChannelRepository
    post_media: PostMediaRepository
    channels: ChannelDirectory
    workspace: WorkspaceDirectory


class PostingUnitOfWork(ABC):
    """Opens a transaction for creating and scheduling a post.

    Leaving the context normally commits; leaving it with an exception rolls
    back. Each ``begin()`` is its own transaction, independent of any HTTP
    request session.
    """

    @abstractmethod
    def begin(self) -> AbstractAsyncContextManager[PostingTx]:
        """Return a context manager that yields a :class:`PostingTx`."""


@dataclass(frozen=True)
class StoredScheduleResult:
    """What an idempotency key remembers about a post it already created."""

    post_id: UUID


@dataclass(frozen=True)
class Reservation:
    """Outcome of :meth:`IdempotencyStore.reserve`.

    Exactly one of these holds: ``token`` is set (this caller owns the key and
    must ``complete`` or ``release`` it), ``existing`` is set (a previous call
    finished), or ``in_progress`` is ``True`` (another call holds the key).
    """

    token: str | None = None
    existing: StoredScheduleResult | None = None
    in_progress: bool = False


class IdempotencyStore(ABC):
    """Remembers create-and-schedule requests so a repeat doesn't create a second post."""

    @abstractmethod
    async def reserve(self, key: str) -> Reservation:
        """Claim ``key`` for this caller, or report who already has it."""

    @abstractmethod
    async def complete(self, key: str, token: str, result: StoredScheduleResult) -> None:
        """Record the finished result under ``key`` if ``token`` still owns it."""

    @abstractmethod
    async def release(self, key: str, token: str) -> None:
        """Drop the claim on ``key`` if ``token`` still owns it."""

    @abstractmethod
    async def forget(self, key: str, post_id: UUID) -> None:
        """Delete ``key`` only if it still records ``post_id`` (used when that post is gone).

        A concurrent call may already have replaced the stale result with its
        own claim; that claim must survive.
        """
