"""MarkPublishingUseCase — Layer 2.

Idempotent state transition called by the scheduler poller before fanning a
post out to channel publish jobs. Transitions ``SCHEDULED`` -> ``PUBLISHING``
and is a no-op if the post is already PUBLISHING (so a re-run after a worker
crash is safe).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import PostNotFoundError
from ..entities.post import PostStatus
from .ports import PostRepository


@dataclass
class MarkPublishingInput:
    """Input DTO for :class:`MarkPublishingUseCase`."""

    post_id: UUID


@dataclass
class MarkPublishingOutput:
    """Output DTO returned by :class:`MarkPublishingUseCase`."""

    post_id: UUID
    status: PostStatus
    already_publishing: bool


class MarkPublishingUseCase:
    """Transition a scheduled post into the PUBLISHING state (idempotent)."""

    def __init__(self, post_repo: PostRepository) -> None:
        """Wire the use case with its persistence port."""
        self._post_repo = post_repo

    async def execute(self, input_dto: MarkPublishingInput) -> MarkPublishingOutput:
        """Mark the post PUBLISHING.

        Raises:
            PostNotFoundError: If the post does not exist or is deleted.
            PostNotScheduledError: If the post is not SCHEDULED or PUBLISHING.
        """
        post = await self._post_repo.get_by_id(input_dto.post_id)
        if post is None:
            raise PostNotFoundError(f"Post {input_dto.post_id} not found")

        already = post.status == PostStatus.PUBLISHING
        post.mark_publishing()
        if not already:
            await self._post_repo.save(post)
        return MarkPublishingOutput(post_id=post.id, status=post.status, already_publishing=already)
