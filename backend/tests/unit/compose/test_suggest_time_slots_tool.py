"""Unit tests for ``SuggestTimeSlotsTool`` props.

The frontend validates ``TimeSlotSuggestion`` props with Zod and refuses to
render on failure, so the tool must emit the keys ``TimeSlotSuggestion.tsx``
expects.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from modules.compose.interface_adapters.tools import SuggestTimeSlotsTool
from modules.compose.use_cases.ports import ToolContext


@pytest.mark.asyncio
async def test_time_slots_use_the_keys_the_card_validates() -> None:
    """``TimeSlotSuggestion.tsx`` requires ``label``, ``iso`` and ``engagement_score``."""
    ctx = ToolContext(session_id="s1", user_id=uuid4(), workspace_id=uuid4())
    result = await SuggestTimeSlotsTool().execute({"platform": "instagram"}, ctx)
    assert result.component is not None
    slots = result.component["props"]["slots"]
    assert len(slots) == 3
    for slot in slots:
        assert set(slot) == {"label", "iso", "engagement_score"}
        assert 0 <= slot["engagement_score"] <= 1
