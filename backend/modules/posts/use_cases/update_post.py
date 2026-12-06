"""UpdatePostUseCase — Layer 2.

Edits the draft content and/or target channel list of a DRAFT post. Posts
not in DRAFT status reject edits.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..entities.exceptions import EmptyContentError, PostNotDraftError, PostNotFoundError
from ..entities.post import PostStatus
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
        """
        post = await self._post_repo.get_by_id(input_dto.post_id)
        if post is None:
            raise PostNotFoundError(f"Post {input_dto.post_id} not found")
        if post.status != PostStatus.DRAFT:
            raise PostNotDraftError(f"Post {post.id} is in status {post.status.value}, cannot edit")

        existing_targets_raw = post.content.get("_target_channel_ids", []) if post.content else []
        existing_targets: list[UUID] = []
        for raw in existing_targets_raw:
            try:
                existing_targets.append(UUID(str(raw)))
            except (TypeError, ValueError):
                continue

        if input_dto.content is not None:
            if not input_dto.content or not any(bool(v) for v in input_dto.content.values()):
                raise EmptyContentError("Post content cannot be empty")
            new_content = dict(input_dto.content)
        else:
            new_content = {
                k: v for k, v in (post.content or {}).items() if k != "_target_channel_ids"
            }

        targets = (
            list(input_dto.target_channel_ids)
            if input_dto.target_channel_ids is not None
            else existing_targets
        )
        new_content["_target_channel_ids"] = [str(cid) for cid in targets]

        post.content = new_content
        post._touch()  # noqa: SLF001 -- entity-internal helper, intentional within domain
        await self._post_repo.save(post)

        return UpdatePostOutput(
            post_id=post.id,
            status=post.status,
            content={k: v for k, v in new_content.items() if k != "_target_channel_ids"},
            target_channel_ids=targets,
        )
