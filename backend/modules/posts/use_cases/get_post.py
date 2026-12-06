"""GetPostUseCase — Layer 2.

Fetches a single post along with its fan-out :class:`PostChannel` rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from ..entities.exceptions import PostNotFoundError
from ..entities.post import PostStatus
from ..entities.post_channel import PostChannelStatus
from .ports import PostChannelRepository, PostRepository


@dataclass
class GetPostInput:
    """Input DTO for :class:`GetPostUseCase`."""

    post_id: UUID


@dataclass
class PostChannelView:
    """Read-model projection of a :class:`PostChannel` for API output."""

    id: UUID
    channel_id: UUID
    status: PostChannelStatus
    platform_post_id: str | None
    platform_url: str | None
    attempt_count: int
    last_error: str | None
    next_retry_at: datetime | None
    scheduled_at_utc: datetime | None
    published_at: datetime | None


@dataclass
class GetPostOutput:
    """Output DTO returned by :class:`GetPostUseCase`."""

    post_id: UUID
    workspace_id: UUID
    created_by: UUID
    status: PostStatus
    content: dict
    target_channel_ids: list[UUID]
    scheduled_at_utc: datetime | None
    user_timezone: str | None
    created_at: datetime | None
    updated_at: datetime | None
    channels: list[PostChannelView] = field(default_factory=list)


class GetPostUseCase:
    """Read-only fetch of a post by id, eager-loading its channels."""

    def __init__(
        self,
        post_repo: PostRepository,
        post_channel_repo: PostChannelRepository,
    ) -> None:
        """Wire the use case with its persistence ports."""
        self._post_repo = post_repo
        self._post_channel_repo = post_channel_repo

    async def execute(self, input_dto: GetPostInput) -> GetPostOutput:
        """Return the post + its channels.

        Raises:
            PostNotFoundError: If the post does not exist or is deleted.
        """
        post = await self._post_repo.get_by_id(input_dto.post_id)
        if post is None:
            raise PostNotFoundError(f"Post {input_dto.post_id} not found")

        channels = await self._post_channel_repo.list_by_post(post.id)
        targets_raw = post.content.get("_target_channel_ids", []) if post.content else []
        targets: list[UUID] = []
        for raw in targets_raw:
            try:
                targets.append(UUID(str(raw)))
            except (TypeError, ValueError):
                continue
        return GetPostOutput(
            post_id=post.id,
            workspace_id=post.workspace_id,
            created_by=post.created_by,
            status=post.status,
            content={k: v for k, v in (post.content or {}).items() if k != "_target_channel_ids"},
            target_channel_ids=targets,
            scheduled_at_utc=post.scheduled_at_utc,
            user_timezone=post.user_timezone,
            created_at=post.created_at,
            updated_at=post.updated_at,
            channels=[
                PostChannelView(
                    id=ch.id,
                    channel_id=ch.channel_id,
                    status=ch.status,
                    platform_post_id=ch.platform_post_id,
                    platform_url=ch.platform_url,
                    attempt_count=ch.attempt_count,
                    last_error=ch.last_error,
                    next_retry_at=ch.next_retry_at,
                    scheduled_at_utc=ch.scheduled_at_utc,
                    published_at=ch.published_at,
                )
                for ch in channels
            ],
        )
