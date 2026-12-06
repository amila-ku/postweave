"""UnschedulePostUseCase — Layer 2.

Cancels a SCHEDULED post, returning it to DRAFT and removing its pending
:class:`PostChannel` fan-out rows.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import PostNotFoundError
from ..entities.post import PostStatus
from .ports import PostChannelRepository, PostRepository


@dataclass
class UnschedulePostInput:
    """Input DTO for :class:`UnschedulePostUseCase`."""

    post_id: UUID


@dataclass
class UnschedulePostOutput:
    """Output DTO returned by :class:`UnschedulePostUseCase`."""

    post_id: UUID
    status: PostStatus


class UnschedulePostUseCase:
    """Cancel a scheduled post and clean up its fan-out rows."""

    def __init__(
        self,
        post_repo: PostRepository,
        post_channel_repo: PostChannelRepository,
    ) -> None:
        """Wire the use case with its persistence ports."""
        self._post_repo = post_repo
        self._post_channel_repo = post_channel_repo

    async def execute(self, input_dto: UnschedulePostInput) -> UnschedulePostOutput:
        """Unschedule the post.

        Raises:
            PostNotFoundError: If the post does not exist or is deleted.
            PostNotScheduledError: Bubbled from :meth:`Post.unschedule`.
        """
        post = await self._post_repo.get_by_id(input_dto.post_id)
        if post is None:
            raise PostNotFoundError(f"Post {input_dto.post_id} not found")

        post.unschedule()
        await self._post_repo.save(post)
        await self._post_channel_repo.delete_for_post(post.id)

        return UnschedulePostOutput(post_id=post.id, status=post.status)
