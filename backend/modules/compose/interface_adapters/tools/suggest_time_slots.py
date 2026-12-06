"""``suggest_time_slots`` tool — emits an A2UI ``TimeSlotSuggestion``.

Phase 2 implementation returns three deterministic slots so the rest of the
compose flow can be wired and tested end-to-end. The real implementation
(Phase 3) will hit the analytics module and rank by engagement. The shape
of the returned A2UI props is the long-term contract — only the values
will change once the analytics integration lands.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ...use_cases.ports import ToolContext, ToolPort, ToolResult
from ._common import stable_component_id, summarise_for_llm


def _resolve_zone(tz: str | None) -> ZoneInfo:
    """Return a ZoneInfo for ``tz`` or fall back to UTC if invalid."""
    if not tz:
        return ZoneInfo("UTC")
    try:
        return ZoneInfo(tz)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _stub_slots(workspace_tz: str | None) -> list[dict[str, Any]]:
    """Return three stub slots: today 10am, today 2pm, tomorrow 10am.

    Slots are anchored in the workspace timezone and converted to UTC for
    the wire payload, mirroring how the real analytics call will work.
    """
    # TODO(#compose-analytics): replace stubs with analytics-backed ranking.
    zone = _resolve_zone(workspace_tz)
    now_local = datetime.now(zone)
    today = now_local.replace(hour=10, minute=0, second=0, microsecond=0)
    if today <= now_local:
        # If 10am has already passed locally, push to tomorrow so the slot
        # remains schedulable.
        today = today + timedelta(days=1)
    afternoon = today.replace(hour=14)
    tomorrow_morning = today + timedelta(days=1)

    slots = [
        ("Best in the morning", today, 0.92),
        ("Strong afternoon engagement", afternoon, 0.81),
        ("Tomorrow morning", tomorrow_morning, 0.74),
    ]
    return [
        {
            "label": label,
            "iso_utc": dt.astimezone(UTC).isoformat(),
            "score": score,
        }
        for label, dt, score in slots
    ]


class SuggestTimeSlotsTool(ToolPort):
    """Suggest 3 publish-time slots and mount a ``TimeSlotSuggestion`` card."""

    name = "suggest_time_slots"
    description = (
        "Suggest three publish-time slots and mount a TimeSlotSuggestion card. "
        "Slots are in the workspace timezone (defaults to UTC)."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "platform": {
                "type": ["string", "null"],
                "description": "Optional platform context; ignored in the Phase 2 stub.",
            },
            "workspace_timezone": {
                "type": ["string", "null"],
                "description": "IANA tz name (e.g. 'America/Los_Angeles'). Defaults to UTC.",
            },
        },
    }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Build the ``TimeSlotSuggestion`` component."""
        workspace_tz = args.get("workspace_timezone")
        slots = _stub_slots(workspace_tz)
        component_id = stable_component_id("time-slots")
        props: dict[str, Any] = {
            "platform": args.get("platform"),
            "timezone": workspace_tz or "UTC",
            "slots": slots,
        }
        return ToolResult(
            tool_use_id="",
            tool_name=self.name,
            component={
                "id": component_id,
                "type": "TimeSlotSuggestion",
                "props": props,
            },
            tool_result_content=summarise_for_llm("TimeSlotSuggestion", props),
        )
