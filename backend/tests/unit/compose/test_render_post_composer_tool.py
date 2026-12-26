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
async def test_dict_draft_keeps_supported_platforms_and_time_kept() -> None:
    props = await _props(
        {
            "platforms": ["facebook", "myspace"],
            "draft": {"facebook": "Hi", "myspace": "x", "tiktok": 3},
            "suggested_time": "2026-12-28T09:00:00+00:00",
        }
    )
    assert props["platforms"] == ["facebook"]
    assert props["draft"] == {"facebook": "Hi"}
    assert props["suggested_time"] == "2026-12-28T09:00:00+00:00"


@pytest.mark.asyncio
async def test_given_char_limits_are_filtered_to_supported_integers() -> None:
    props = await _props(
        {
            "platforms": ["twitter"],
            "draft": "x",
            "char_limits": {"twitter": 280, "myspace": 10, "facebook": "lots"},
        }
    )
    assert props["char_limits"] == {"twitter": 280}


@pytest.mark.asyncio
async def test_time_slots_use_the_keys_the_card_validates() -> None:
    """``TimeSlotSuggestion.tsx`` requires ``label``, ``iso`` and ``engagement_score``."""
    from modules.compose.interface_adapters.tools import SuggestTimeSlotsTool

    result = await SuggestTimeSlotsTool().execute({"platform": "instagram"}, _ctx())
    assert result.component is not None
    slots = result.component["props"]["slots"]
    assert len(slots) == 3
    for slot in slots:
        assert set(slot) == {"label", "iso", "engagement_score"}
        assert 0 <= slot["engagement_score"] <= 1
