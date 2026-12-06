"""Unit tests for :class:`CreatePostUseCase`."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.posts.entities.exceptions import EmptyContentError
from modules.posts.entities.post import PostStatus
from modules.posts.use_cases.create_post import (
    CreatePostInput,
    CreatePostUseCase,
)


def _make_use_case() -> tuple[CreatePostUseCase, AsyncMock]:
    """Build a use case with an AsyncMock repository."""
    repo = AsyncMock()
    return CreatePostUseCase(repo), repo


async def test_create_post_persists_draft() -> None:
    """Happy path: a draft post is persisted with the requested content."""
    use_case, repo = _make_use_case()
    workspace_id = uuid4()
    user_id = uuid4()
    channel_a = uuid4()
    channel_b = uuid4()

    output = await use_case.execute(
        CreatePostInput(
            workspace_id=workspace_id,
            created_by=user_id,
            content={"twitter": {"text": "hi"}},
            target_channel_ids=[channel_a, channel_b],
        )
    )

    repo.save.assert_awaited_once()
    saved = repo.save.await_args.args[0]
    assert saved.status == PostStatus.DRAFT
    assert saved.workspace_id == workspace_id
    assert saved.created_by == user_id
    assert saved.content["twitter"] == {"text": "hi"}
    # Targets are stored on the entity under the reserved key.
    assert set(saved.content["_target_channel_ids"]) == {str(channel_a), str(channel_b)}

    assert output.post_id == saved.id
    assert output.target_channel_ids == [channel_a, channel_b]
    assert output.status == PostStatus.DRAFT


async def test_create_post_rejects_empty_content() -> None:
    """Empty content must raise :class:`EmptyContentError`."""
    use_case, repo = _make_use_case()
    with pytest.raises(EmptyContentError):
        await use_case.execute(
            CreatePostInput(
                workspace_id=uuid4(),
                created_by=uuid4(),
                content={},
                target_channel_ids=[],
            )
        )
    repo.save.assert_not_awaited()


async def test_create_post_rejects_all_empty_variants() -> None:
    """Content dict with only empty values is rejected."""
    use_case, _ = _make_use_case()
    with pytest.raises(EmptyContentError):
        await use_case.execute(
            CreatePostInput(
                workspace_id=uuid4(),
                created_by=uuid4(),
                content={"twitter": {}, "instagram": None},
                target_channel_ids=[],
            )
        )
