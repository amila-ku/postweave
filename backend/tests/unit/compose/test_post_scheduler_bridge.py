"""Unit tests for :class:`PostsModulePostSchedulerBridge`."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from core.exceptions import ValidationError
from modules.compose.interface_adapters.tools.post_scheduler_bridge import (
    PostsModulePostSchedulerBridge,
)
from modules.compose.use_cases.ports import SchedulePostBridgeInput
from modules.posts.entities.channel_targeting import TargetChannel
from modules.posts.use_cases.create_and_schedule_post import CreateAndSchedulePostOutput
from modules.posts.use_cases.get_posting_context import PostingContext

WS, USER = uuid4(), uuid4()
CHANNEL = TargetChannel(id=uuid4(), platform="twitter", name="@brand", is_active=True)


def _input(**overrides: object) -> SchedulePostBridgeInput:
    values: dict[str, object] = {
        "workspace_id": WS,
        "user_id": USER,
        "session_id": "s1",
        "platforms": ["twitter"],
        "content": "Hello",
        "scheduled_at": datetime.now(UTC) + timedelta(days=1),
    }
    values.update(overrides)
    return SchedulePostBridgeInput(**values)  # type: ignore[arg-type]


def _output() -> CreateAndSchedulePostOutput:
    return CreateAndSchedulePostOutput(
        post_id=uuid4(),
        scheduled_at_utc=datetime.now(UTC) + timedelta(days=1),
        user_timezone="Asia/Colombo",
        platforms=["twitter"],
        channels=[CHANNEL],
        replayed=True,
    )


async def test_maps_input_with_session_scope_and_output_back() -> None:
    use_case = AsyncMock()
    expected = _output()
    use_case.execute = AsyncMock(return_value=expected)
    bridge = PostsModulePostSchedulerBridge(use_case, AsyncMock())
    media = uuid4()

    out = await bridge.create_and_schedule(
        _input(channel_ids=[str(CHANNEL.id)], media_asset_ids=[str(media)])
    )

    sent = use_case.execute.await_args.args[0]
    assert sent.workspace_id == WS and sent.created_by == USER
    assert sent.idempotency_scope == "s1" and sent.source == "compose"
    assert sent.channel_ids == [CHANNEL.id] and sent.media_ids == [media]
    assert out.post_id == str(expected.post_id) and out.already_existed is True
    assert out.user_timezone == "Asia/Colombo"
    assert [(c.id, c.name) for c in out.channels] == [(str(CHANNEL.id), "@brand")]


@pytest.mark.parametrize("field", ["channel_ids", "media_asset_ids"])
async def test_invalid_ids_are_a_validation_error(field: str) -> None:
    use_case = AsyncMock()
    bridge = PostsModulePostSchedulerBridge(use_case, AsyncMock())
    with pytest.raises(ValidationError, match=field):
        await bridge.create_and_schedule(_input(**{field: ["not-a-uuid"]}))
    use_case.execute.assert_not_called()


async def test_scheduling_finishes_even_if_caller_is_cancelled() -> None:
    finished = asyncio.Event()

    async def slow_execute(_: object) -> CreateAndSchedulePostOutput:
        await asyncio.sleep(0.05)
        finished.set()
        return _output()

    use_case = AsyncMock()
    use_case.execute = slow_execute
    bridge = PostsModulePostSchedulerBridge(use_case, AsyncMock())

    caller = asyncio.create_task(bridge.create_and_schedule(_input()))
    await asyncio.sleep(0.01)
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await caller
    await asyncio.wait_for(finished.wait(), timeout=1)  # the inner work still completed


async def test_posting_context_is_mapped() -> None:
    ctx_uc = AsyncMock()
    ctx_uc.execute = AsyncMock(return_value=PostingContext(timezone="UTC", channels=[CHANNEL]))
    bridge = PostsModulePostSchedulerBridge(AsyncMock(), ctx_uc)
    summary = await bridge.get_posting_context(WS)
    ctx_uc.execute.assert_awaited_once_with(WS)
    assert summary.timezone == "UTC" and summary.channels[0].platform == "twitter"
