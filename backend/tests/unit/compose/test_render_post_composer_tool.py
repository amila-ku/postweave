"""Unit tests for ``RenderPostComposerTool`` prop normalisation.

The frontend validates ``PostComposer`` props with Zod and refuses to render
on failure, so the tool must emit the shape ``PostComposer.tsx`` expects.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from modules.compose.interface_adapters.tools import RenderPostComposerTool
from modules.compose.use_cases.ports import ToolContext


def _ctx() -> ToolContext:
    return ToolContext(session_id="s1", user_id=uuid4(), workspace_id=uuid4())


async def _props(args: dict[str, Any]) -> dict[str, Any]:
    result = await RenderPostComposerTool().execute(args, _ctx())
    assert result.component is not None
    props: dict[str, Any] = result.component["props"]
    return props


@pytest.mark.asyncio
async def test_string_draft_is_copied_to_each_platform_and_null_time_dropped() -> None:
    props = await _props(
        {"platforms": ["instagram", "twitter"], "draft": "Hello", "suggested_time": None}
    )
    assert props == {
        "platforms": ["instagram", "twitter"],
        "draft": {"instagram": "Hello", "twitter": "Hello"},
        "char_limits": {"instagram": 2200, "twitter": 280},
    }


@pytest.mark.asyncio
async def test_dict_draft_and_time_are_kept_and_unsupported_platforms_dropped() -> None:
    props = await _props(
        {
            "platforms": ["facebook", "myspace"],
            "draft": {"facebook": "Hi", "myspace": "x", "tiktok": "not selected", "twitter": 3},
            "suggested_time": "2026-12-28T09:00:00+00:00",
        }
    )
    assert props["platforms"] == ["facebook"]
    assert props["draft"] == {"facebook": "Hi"}
    assert props["suggested_time"] == "2026-12-28T09:00:00+00:00"


@pytest.mark.asyncio
async def test_platform_names_are_normalised() -> None:
    props = await _props(
        {"platforms": ["X", " Instagram ", "twitter"], "draft": {"x": "Hi", "INSTAGRAM": "Yo"}}
    )
    assert props["platforms"] == ["twitter", "instagram"]
    assert props["draft"] == {"twitter": "Hi", "instagram": "Yo"}


@pytest.mark.asyncio
async def test_no_supported_platform_is_a_tool_error_without_a_card() -> None:
    result = await RenderPostComposerTool().execute(
        {"platforms": ["myspace"], "draft": "Hi"}, _ctx()
    )
    assert result.is_error is True
    assert result.component is None
    assert "instagram" in str(result.tool_result_content)


@pytest.mark.asyncio
async def test_given_char_limits_override_defaults_for_selected_platforms_only() -> None:
    props = await _props(
        {
            "platforms": ["twitter", "facebook"],
            "draft": "x",
            "char_limits": {"twitter": 250, "myspace": 10, "facebook": "lots", "tiktok": 9},
        }
    )
    assert props["char_limits"] == {"twitter": 250, "facebook": 63206}
