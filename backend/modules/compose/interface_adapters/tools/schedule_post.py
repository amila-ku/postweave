"""``schedule_post`` tool — action tool that schedules the post.

Unlike the other tools (which only mount UI), this one calls the posts
module's create + schedule use cases via the injected
:class:`PostSchedulerPort`, then mounts a ``ScheduleConfirmation`` card.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from core.telemetry import get_logger

from ...use_cases.ports import (
    PostSchedulerPort,
    SchedulePostBridgeInput,
    ToolContext,
    ToolPort,
    ToolResult,
)
from ._common import stable_component_id, summarise_for_llm

logger = get_logger(__name__)


def _parse_iso_utc(raw: str) -> datetime:
    """Parse an ISO 8601 string into a UTC-aware datetime."""
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class SchedulePostTool(ToolPort):
    """Schedule the post and mount a ``ScheduleConfirmation`` card."""

    name = "schedule_post"
    description = (
        "Persist the draft and schedule it across the requested platforms at "
        "the given ISO 8601 UTC time. Mounts a ScheduleConfirmation card. "
        "Only call after the user has confirmed the draft and time."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "platforms": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Target platforms.",
            },
            "content": {
                "type": "string",
                "description": "Post body text.",
            },
            "scheduled_at": {
                "type": "string",
                "description": "ISO 8601 UTC timestamp.",
            },
            "media_asset_ids": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional R2 asset ids attached to the post.",
            },
        },
        "required": ["platforms", "content", "scheduled_at"],
    }

    def __init__(self, scheduler: PostSchedulerPort) -> None:
        """Wire the tool with its bridge to the posts module."""
        self._scheduler = scheduler

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Create+schedule the post, then build a ``ScheduleConfirmation``."""
        platforms = [str(p) for p in (args.get("platforms") or [])]
        content = str(args.get("content") or "")
        scheduled_raw = str(args.get("scheduled_at") or "")
        media_asset_ids = [str(x) for x in (args.get("media_asset_ids") or [])]

        if not platforms or not content or not scheduled_raw:
            return _error_result(
                self.name,
                "schedule_post requires platforms, content, and scheduled_at.",
            )

        if ctx.workspace_id is None:
            return _error_result(
                self.name,
                "Cannot schedule a post without an active workspace context.",
            )

        try:
            scheduled_at = _parse_iso_utc(scheduled_raw)
        except (ValueError, TypeError) as exc:
            return _error_result(self.name, f"Invalid scheduled_at ISO timestamp: {exc}")

        try:
            bridge_out = await self._scheduler.create_and_schedule(
                SchedulePostBridgeInput(
                    workspace_id=ctx.workspace_id,
                    user_id=ctx.user_id,
                    platforms=platforms,
                    content=content,
                    scheduled_at=scheduled_at,
                    media_asset_ids=media_asset_ids,
                )
            )
        except Exception as exc:  # noqa: BLE001 — bounded at tool boundary
            logger.warning(
                "compose.tool.schedule_post.failed",
                error=str(exc),
                session_id=ctx.session_id,
            )
            return _error_result(self.name, f"Failed to schedule post: {exc}")

        component_id = stable_component_id("schedule-confirmation")
        props: dict[str, Any] = {
            "post_ids": list(bridge_out.post_ids),
            "platforms": list(bridge_out.platforms),
            "scheduled_at_utc": bridge_out.scheduled_at.isoformat(),
        }
        return ToolResult(
            tool_use_id="",
            tool_name=self.name,
            component={
                "id": component_id,
                "type": "ScheduleConfirmation",
                "props": props,
            },
            tool_result_content=summarise_for_llm("ScheduleConfirmation", props),
        )


def _error_result(tool_name: str, message: str) -> ToolResult:
    """Build a tool_result with ``is_error=True`` and no component."""
    return ToolResult(
        tool_use_id="",
        tool_name=tool_name,
        component=None,
        tool_result_content=message,
        is_error=True,
    )
