"""CreatePostUseCase — Layer 2.

Creates a new DRAFT post with per-platform content and a list of target
channel ids (stored for later scheduling).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from shared.ids import new_id

from ..entities.exceptions import EmptyContentError
from ..entities.post import Post, PostStatus
from .ports import PostRepository


@dataclass
class CreatePostInput:
    """Input DTO for :class:`CreatePostUseCase`."""

    workspace_id: UUID
    created_by: UUID
    content: dict
    target_channel_ids: list[UUID] = field(default_factory=list)


@dataclass
class CreatePostOutput:
    """Output DTO returned by :class:`CreatePostUseCase`."""

    post_id: UUID
    workspace_id: UUID
    status: PostStatus
    content: dict
    target_channel_ids: list[UUID]
    created_at: datetime


class CreatePostUseCase:
    """Create a new DRAFT post for the active workspace.

    Target channel ids are validated by the workspace/channels module
    elsewhere — this use case persists them as part of the draft so the
    later :class:`SchedulePostUseCase` can fan them out into
    :class:`PostChannel` rows.
    """

    def __init__(self, post_repo: PostRepository) -> None:
        """Wire the use case with its persistence port."""
        self._post_repo = post_repo

    async def execute(self, input_dto: CreatePostInput) -> CreatePostOutput:
        """Create the draft and return its id + state.

        Raises:
            EmptyContentError: If ``content`` is empty or contains no
                non-empty platform variants.
        """
        if not input_dto.content or not any(bool(v) for v in input_dto.content.values()):
            raise EmptyContentError("Post content cannot be empty")

        now = datetime.now(UTC)
        # Persist target_channel_ids inside content under a reserved key so
        # the schedule use case can later fan them out into PostChannel rows
        # without changing the ORM shape. The reserved key starts with `_`
        # so it never collides with a real platform name.
        content = dict(input_dto.content)
        content["_target_channel_ids"] = [str(cid) for cid in input_dto.target_channel_ids]

        post = Post(
            id=new_id(),
            workspace_id=input_dto.workspace_id,
            created_by=input_dto.created_by,
            content=content,
            status=PostStatus.DRAFT,
            created_at=now,
            updated_at=now,
        )
        await self._post_repo.save(post)

        return CreatePostOutput(
            post_id=post.id,
            workspace_id=post.workspace_id,
            status=post.status,
            content=input_dto.content,
            target_channel_ids=list(input_dto.target_channel_ids),
            created_at=now,
        )
