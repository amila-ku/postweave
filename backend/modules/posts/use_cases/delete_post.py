"""DeletePostUseCase — Layer 2.

Soft-deletes a post. Per ADR-009, hard deletion happens via the nightly
GDPR purge job after the grace period.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import PostNotFoundError
from .ports import PostRepository


@dataclass
class DeletePostInput:
    """Input DTO for :class:`DeletePostUseCase`."""

    post_id: UUID


@dataclass
class DeletePostOutput:
    """Output DTO returned by :class:`DeletePostUseCase`."""

    post_id: UUID
    deleted: bool


class DeletePostUseCase:
    """Soft-delete a post (sets ``deleted_at``)."""

    def __init__(self, post_repo: PostRepository) -> None:
        """Wire the use case with its persistence port."""
        self._post_repo = post_repo

    async def execute(self, input_dto: DeletePostInput) -> DeletePostOutput:
        """Soft-delete the post.

        Raises:
            PostNotFoundError: If the post is missing or already deleted.
        """
        post = await self._post_repo.get_by_id(input_dto.post_id)
        if post is None:
            raise PostNotFoundError(f"Post {input_dto.post_id} not found")

        post.soft_delete()
        await self._post_repo.save(post)
        return DeletePostOutput(post_id=post.id, deleted=True)
