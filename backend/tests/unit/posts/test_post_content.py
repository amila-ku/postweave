"""Unit tests for the stored post content format and the use cases built on it."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.posts.entities.exceptions import EmptyContentError, ReservedContentKeyError
from modules.posts.entities.post import Post, PostStatus
from modules.posts.entities.post_content import (
    TARGET_CHANNEL_IDS_KEY,
    has_platform_content,
    public_content,
    stored_target_channel_ids,
    validate_client_content,
    with_target_channel_ids,
)
from modules.posts.use_cases.create_post import CreatePostInput, CreatePostUseCase
from modules.posts.use_cases.list_queue import ListQueueInput, ListQueueUseCase
from modules.posts.use_cases.update_post import UpdatePostInput, UpdatePostUseCase

# ---- Helpers -------------------------------------------------------------------


def test_public_content_drops_every_reserved_key() -> None:
    """Any ``_``-prefixed key is internal, not only the target ids."""
    content = {"twitter": {"text": "hi"}, TARGET_CHANNEL_IDS_KEY: ["x"], "_future": 1}
    assert public_content(content) == {"twitter": {"text": "hi"}}
    assert public_content(None) == {}


def test_target_channel_ids_round_trip_and_skip_bad_values() -> None:
    """Ids are stored as strings and read back as UUIDs; junk is skipped."""
    a, b = uuid4(), uuid4()
    stored = with_target_channel_ids({"twitter": {"text": "hi"}}, [a, b])
    assert stored[TARGET_CHANNEL_IDS_KEY] == [str(a), str(b)]
    assert stored_target_channel_ids(stored) == [a, b]
    assert stored_target_channel_ids({TARGET_CHANNEL_IDS_KEY: [str(a), "nope", None]}) == [a]
    assert stored_target_channel_ids({TARGET_CHANNEL_IDS_KEY: "not-a-list"}) == []
    assert stored_target_channel_ids(None) == []


def test_validate_client_content_rejects_reserved_keys() -> None:
    """Clients cannot write internal state through ``content``."""
    with pytest.raises(ReservedContentKeyError, match="_target_channel_ids"):
        validate_client_content({"twitter": {"text": "hi"}, TARGET_CHANNEL_IDS_KEY: []})


def test_reserved_keys_do_not_count_as_content() -> None:
    """A post holding only bookkeeping has nothing to publish."""
    assert not has_platform_content({TARGET_CHANNEL_IDS_KEY: [str(uuid4())]})
    with pytest.raises(EmptyContentError):
        validate_client_content({})


def test_schedule_rejects_post_with_only_reserved_keys() -> None:
    """``Post.schedule`` checks platform content, not the raw dict."""
    post = Post(
        id=uuid4(),
        workspace_id=uuid4(),
        created_by=uuid4(),
        content={TARGET_CHANNEL_IDS_KEY: [str(uuid4())]},
    )
    with pytest.raises(EmptyContentError):
        post.schedule(datetime.now(UTC) + timedelta(hours=1), "UTC")


# ---- Use cases -----------------------------------------------------------------


async def test_create_post_rejects_reserved_key_and_saves_nothing() -> None:
    """Create refuses client content that uses a reserved key."""
    repo = AsyncMock()
    with pytest.raises(ReservedContentKeyError):
        await CreatePostUseCase(repo).execute(
            CreatePostInput(
                workspace_id=uuid4(),
                created_by=uuid4(),
                content={"twitter": {"text": "hi"}, "_target_channel_ids": ["spoofed"]},
            )
        )
    repo.save.assert_not_awaited()


async def test_create_post_output_has_no_reserved_keys() -> None:
    """The create response echoes only platform content."""
    output = await CreatePostUseCase(AsyncMock()).execute(
        CreatePostInput(
            workspace_id=uuid4(),
            created_by=uuid4(),
            content={"twitter": {"text": "hi"}},
            target_channel_ids=[uuid4()],
        )
    )
    assert output.content == {"twitter": {"text": "hi"}}


def _draft(content: dict) -> Post:
    return Post(id=uuid4(), workspace_id=uuid4(), created_by=uuid4(), content=content)


async def test_update_keeps_stored_targets_and_hides_them() -> None:
    """A content-only update keeps the stored targets out of the response."""
    target = uuid4()
    post = _draft(with_target_channel_ids({"twitter": {"text": "old"}}, [target]))
    repo = AsyncMock()
    repo.get_by_id.return_value = post

    output = await UpdatePostUseCase(repo).execute(
        UpdatePostInput(post_id=post.id, content={"twitter": {"text": "new"}})
    )

    assert output.content == {"twitter": {"text": "new"}}
    assert output.target_channel_ids == [target]
    assert stored_target_channel_ids(post.content) == [target]


async def test_update_rejects_reserved_key() -> None:
    """Update refuses client content that uses a reserved key."""
    post = _draft(with_target_channel_ids({"twitter": {"text": "old"}}, [uuid4()]))
    repo = AsyncMock()
    repo.get_by_id.return_value = post
    with pytest.raises(ReservedContentKeyError):
        await UpdatePostUseCase(repo).execute(
            UpdatePostInput(post_id=post.id, content={"twitter": {"text": "x"}, "_a": 1})
        )
    repo.save.assert_not_awaited()


async def test_queue_items_carry_target_channel_ids() -> None:
    """Queue items expose the target channels and hide the reserved key."""
    target = uuid4()
    post = Post(
        id=uuid4(),
        workspace_id=uuid4(),
        created_by=uuid4(),
        content=with_target_channel_ids({"twitter": {"text": "hi"}}, [target]),
        status=PostStatus.SCHEDULED,
        scheduled_at_utc=datetime.now(UTC) + timedelta(hours=1),
        user_timezone="UTC",
    )
    repo = AsyncMock()
    repo.list_queue.return_value = [post]

    output = await ListQueueUseCase(repo).execute(ListQueueInput(workspace_id=post.workspace_id))

    assert output.items[0].target_channel_ids == [target]
    assert output.items[0].content == {"twitter": {"text": "hi"}}
