"""Unit tests for :class:`SchedulePostTool`."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.compose.interface_adapters.tools.schedule_post import SchedulePostTool
from modules.compose.use_cases.ports import (
    ChannelSummary,
    SchedulePostBridgeInput,
    SchedulePostBridgeOutput,
    ToolContext,
)
from modules.posts.entities.exceptions import ChannelResolutionError

WHEN = datetime(2027, 1, 5, 3, 30, tzinfo=UTC)


def _ctx(workspace: bool = True) -> ToolContext:
    return ToolContext(
        user_id=uuid4(), workspace_id=uuid4() if workspace else None, session_id="s1"
    )


def _output(**overrides: object) -> SchedulePostBridgeOutput:
    values: dict[str, object] = {
        "post_id": "post-1",
        "scheduled_at": WHEN,
        "user_timezone": "Asia/Colombo",
        "platforms": ["twitter"],
        "channels": [ChannelSummary(id="c1", platform="twitter", name="@brand", is_active=True)],
    }
    values.update(overrides)
    return SchedulePostBridgeOutput(**values)  # type: ignore[arg-type]


def _tool(
    result: object = None, error: Exception | None = None
) -> tuple[SchedulePostTool, AsyncMock]:
    scheduler = AsyncMock()
    scheduler.create_and_schedule = AsyncMock(return_value=result or _output(), side_effect=error)
    return SchedulePostTool(scheduler), scheduler.create_and_schedule


ARGS = {"platforms": ["twitter"], "content": "Hello", "scheduled_at": "2027-01-05T09:00:00+05:30"}


async def test_success_mounts_card_with_frontend_props_and_records_post() -> None:
    tool, call = _tool()
    ctx = _ctx()
    result = await tool.execute(dict(ARGS), ctx)

    assert result.is_error is False
    assert result.component is not None and result.component["type"] == "ScheduleConfirmation"
    # Exactly what ScheduleConfirmation.tsx's Zod schema accepts.
    assert result.component["props"] == {
        "post_id": "post-1",
        "scheduled_at": WHEN.isoformat(),
        "platforms": ["twitter"],
    }
    assert result.scheduled_post is not None
    assert result.scheduled_post.post_id == "post-1"
    assert result.scheduled_post.channel_ids == ["c1"] and result.scheduled_post.excerpt == "Hello"
    assert "2027-01-05T09:00+05:30" in str(result.tool_result_content)  # local time echoed

    bridge_in: SchedulePostBridgeInput = call.await_args.args[0]
    assert bridge_in.workspace_id == ctx.workspace_id and bridge_in.user_id == ctx.user_id
    assert bridge_in.session_id == "s1"
    assert bridge_in.scheduled_at == WHEN and bridge_in.scheduled_at.tzinfo is not None


async def test_offset_times_are_converted_to_utc() -> None:
    tool, call = _tool()
    await tool.execute({**ARGS, "scheduled_at": "2027-01-05T03:30:00Z"}, _ctx())
    assert call.await_args.args[0].scheduled_at == WHEN


@pytest.mark.parametrize(
    ("scheduled_at", "message"),
    [("2027-01-05T09:00:00", "no UTC offset"), ("tomorrow 9am", "ISO 8601")],
)
async def test_naive_or_unparsable_time_is_rejected_without_calling_bridge(
    scheduled_at: str, message: str
) -> None:
    tool, call = _tool()
    result = await tool.execute({**ARGS, "scheduled_at": scheduled_at}, _ctx())
    assert result.is_error and message in str(result.tool_result_content)
    call.assert_not_awaited()


@pytest.mark.parametrize(
    "bad",
    [
        {"platforms": "twitter"},  # a string must not be iterated char by char
        {"content": 42},
        {"channel_ids": [1]},
        {"platform_overrides": ["x"]},
    ],
)
async def test_wrongly_typed_arguments_are_rejected(bad: dict[str, object]) -> None:
    tool, call = _tool()
    result = await tool.execute({**ARGS, **bad}, _ctx())
    assert result.is_error
    call.assert_not_awaited()


async def test_overrides_channels_and_media_are_passed_through() -> None:
    tool, call = _tool()
    await tool.execute(
        {
            **ARGS,
            "platform_overrides": {"twitter": "Short", "facebook": "  "},
            "channel_ids": ["c1"],
            "media_asset_ids": ["m1", "m2"],
        },
        _ctx(),
    )
    bridge_in = call.await_args.args[0]
    assert bridge_in.platform_overrides == {"twitter": "Short"}  # blank override dropped
    assert bridge_in.channel_ids == ["c1"] and bridge_in.media_asset_ids == ["m1", "m2"]


async def test_domain_error_detail_is_returned_to_model() -> None:
    tool, _ = _tool(error=ChannelResolutionError("Can't schedule yet: no X account is connected."))
    result = await tool.execute(dict(ARGS), _ctx())
    assert result.is_error and result.component is None and result.scheduled_post is None
    assert result.tool_result_content == "Can't schedule yet: no X account is connected."


async def test_unexpected_error_text_never_reaches_model() -> None:
    tool, _ = _tool(error=RuntimeError("password=hunter2 at db-host-7"))
    result = await tool.execute(dict(ARGS), _ctx())
    assert result.is_error
    assert "hunter2" not in str(result.tool_result_content)
    assert "internal error" in str(result.tool_result_content)


async def test_no_workspace_is_rejected() -> None:
    tool, call = _tool()
    result = await tool.execute(dict(ARGS), _ctx(workspace=False))
    assert result.is_error
    call.assert_not_awaited()


async def test_replay_is_reported_as_existing() -> None:
    tool, _ = _tool(result=_output(already_existed=True))
    result = await tool.execute(dict(ARGS), _ctx())
    assert "already scheduled" in str(result.tool_result_content)


def test_schema_restricts_platforms() -> None:
    platforms = SchedulePostTool.input_schema["properties"]["platforms"]
    assert platforms["items"]["enum"] == ["instagram", "facebook", "tiktok", "twitter"]
    overrides = SchedulePostTool.input_schema["properties"]["platform_overrides"]
    assert overrides["additionalProperties"] is False
