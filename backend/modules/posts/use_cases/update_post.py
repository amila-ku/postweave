"""UpdatePostUseCase — Layer 2.

Edits the draft content and/or target channel list of a DRAFT post. Posts
not in DRAFT status reject edits.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import PostNotDraftError, PostNotFoundError
from ..entities.post import PostStatus
from ..entities.post_content import (
    public_content,
    stored_target_channel_ids,
    validate_client_content,
    with_target_channel_ids,
)
from .ports import PostRepository


@dataclass
class UpdatePostInput:
    """Input DTO for :class:`UpdatePostUseCase`."""

    post_id: UUID
    content: dict | None = None
    target_channel_ids: list[UUID] | None = None


@dataclass
class UpdatePostOutput:
    """Output DTO returned by :class:`UpdatePostUseCase`."""

    post_id: UUID
    status: PostStatus
    content: dict
    target_channel_ids: list[UUID]


class UpdatePostUseCase:
    """Update a draft post's content and/or target channels.

    Only posts in :attr:`PostStatus.DRAFT` may be edited. Scheduled posts
    must be unscheduled first (or the channel set adjusted via a dedicated
    use case — out of scope here).
    """

    def __init__(self, post_repo: PostRepository) -> None:
        """Wire the use case with its persistence port."""
        self._post_repo = post_repo

    async def execute(self, input_dto: UpdatePostInput) -> UpdatePostOutput:
        """Apply the update and persist.

        Raises:
            PostNotFoundError: If the post does not exist or is deleted.
            PostNotDraftError: If the post is not currently DRAFT.
            EmptyContentError: If the post would have empty content after
                the update.
            ReservedContentKeyError: If ``content`` uses a ``_``-prefixed key.
        """
        post = await self._post_repo.get_by_id(input_dto.post_id)
        if post is None:
            raise PostNotFoundError(f"Post {input_dto.post_id} not found")
        if post.status != PostStatus.DRAFT:
            raise PostNotDraftError(f"Post {post.id} is in status {post.status.value}, cannot edit")

        new_content = (
            validate_client_content(input_dto.content)
            if input_dto.content is not None
            else public_content(post.content)
        )

        targets = (
            list(input_dto.target_channel_ids)
            if input_dto.target_channel_ids is not None
            else stored_target_channel_ids(post.content)
        )

        post.content = with_target_channel_ids(new_content, targets)
        post._touch()  # noqa: SLF001 -- entity-internal helper, intentional within domain
        await self._post_repo.save(post)

        return UpdatePostOutput(
            post_id=post.id,
            status=post.status,
            content=new_content,
            target_channel_ids=targets,
        )
