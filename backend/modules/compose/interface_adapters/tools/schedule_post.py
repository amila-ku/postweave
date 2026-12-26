"""``schedule_post`` tool — action tool that schedules the post.

Unlike the other tools (which only mount UI), this one creates and schedules
a real post through the injected :class:`PostSchedulerPort`, then mounts a
``ScheduleConfirmation`` card. Errors go back to the model as text it can
relay: a ``DomainError``'s user-safe ``detail``, or a generic message for
anything unexpected (never raw exception text).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from core.exceptions import DomainError
from core.telemetry import get_logger
from shared.platforms import SUPPORTED_PLATFORMS
from shared.timezones import resolve_zone

from ...entities.compose_session import ScheduledPostRecord
from ...use_cases.ports import (
    PostSchedulerPort,
    SchedulePostBridgeInput,
    SchedulePostBridgeOutput,
    ToolContext,
    ToolPort,
    ToolResult,
)
from ._common import stable_component_id

logger = get_logger(__name__)

_PLATFORMS = list(SUPPORTED_PLATFORMS)
_EXCERPT_CHARS = 80
_INTERNAL_ERROR = (
    "Scheduling failed because of an internal error. Nothing was confirmed — "
    "check the queue before trying again."
)


class _ArgumentError(ValueError):
    """The model sent arguments that don't match the schema."""


def _parse_scheduled_at(raw: str) -> datetime:
    """Parse an ISO 8601 time that carries an explicit offset; return it in UTC.

    Raises:
        _ArgumentError: If the value isn't ISO 8601 or has no offset.
    """
    try:
        dt = datetime.fromisoformat(raw.strip())
    except ValueError as exc:
        raise _ArgumentError(
            "scheduled_at must be an ISO 8601 time, e.g. 2027-01-05T09:00:00+05:30."
        ) from exc
    if dt.tzinfo is None:
        raise _ArgumentError(
            "scheduled_at has no UTC offset. Convert the user's time using the workspace "
            "timezone and include the offset, e.g. 2027-01-05T09:00:00+05:30."
        )
    return dt.astimezone(UTC)


def _string_list(args: dict[str, Any], name: str) -> list[str]:
    """Return ``args[name]`` as a list of strings (missing → empty)."""
    value = args.get(name)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise _ArgumentError(f"{name} must be a list of strings.")
    return list(value)


def _overrides(args: dict[str, Any]) -> dict[str, str]:
    """Return ``platform_overrides`` as ``{platform: text}`` (missing → empty)."""
    value = args.get("platform_overrides")
    if value is None:
        return {}
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise _ArgumentError("platform_overrides must map platform names to text.")
    return {k: v for k, v in value.items() if v.strip()}


def _local_time(out: SchedulePostBridgeOutput) -> str:
    """Return the scheduled time in the post's timezone, for the model to echo."""
    zone = resolve_zone(out.user_timezone)
    return out.scheduled_at.astimezone(zone).isoformat(timespec="minutes")


class SchedulePostTool(ToolPort):
    """Schedule the post and mount a ``ScheduleConfirmation`` card."""

    name = "schedule_post"
    description = (
        "Create and schedule the post on the requested platforms at the given time, "
        "then mount a ScheduleConfirmation card. Only call after the user has "
        "confirmed the text, platforms and time. Returns an error explaining what to "
        "fix (e.g. pick between several accounts, attach media, shorten text)."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "platforms": {
                "type": "array",
                "items": {"type": "string", "enum": _PLATFORMS},
                "uniqueItems": True,
                "minItems": 1,
                "description": "Target platforms.",
            },
            "content": {
                "type": "string",
                "description": "Post text, used for every platform without an override.",
            },
            "platform_overrides": {
                "type": "object",
                "properties": {p: {"type": "string"} for p in _PLATFORMS},
                "additionalProperties": False,
                "description": "Optional per-platform text replacing `content`.",
            },
            "scheduled_at": {
                "type": "string",
                "description": (
                    "ISO 8601 time with an explicit UTC offset or Z, "
                    "e.g. 2027-01-05T09:00:00+05:30."
                ),
            },
            "channel_ids": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Only when the user picked specific accounts (from the context "
                    "or a previous error listing them). Omit to use each platform's "
                    "only account."
                ),
            },
            "media_asset_ids": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Ids of media the user picked, in display order.",
            },
        },
        "required": ["platforms", "content", "scheduled_at"],
    }

    def __init__(self, scheduler: PostSchedulerPort) -> None:
        """Wire the tool with its bridge to the posts module."""
        self._scheduler = scheduler

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Create+schedule the post, then build a ``ScheduleConfirmation``."""
        if ctx.workspace_id is None:
            return _error_result(self.name, "Cannot schedule a post without an active workspace.")

        try:
            platforms = _string_list(args, "platforms")
            content = args.get("content")
            if not isinstance(content, str):
                raise _ArgumentError("content must be a string.")
            scheduled_raw = args.get("scheduled_at")
            if not isinstance(scheduled_raw, str):
                raise _ArgumentError("scheduled_at is required.")
            scheduled_at = _parse_scheduled_at(scheduled_raw)
            bridge_in = SchedulePostBridgeInput(
                workspace_id=ctx.workspace_id,
                user_id=ctx.user_id,
                session_id=ctx.session_id,
                platforms=platforms,
                content=content,
                scheduled_at=scheduled_at,
                platform_overrides=_overrides(args),
                channel_ids=_string_list(args, "channel_ids"),
                media_asset_ids=_string_list(args, "media_asset_ids"),
            )
        except _ArgumentError as exc:
            return _error_result(self.name, str(exc))

        try:
            out = await self._scheduler.create_and_schedule(bridge_in)
        except DomainError as exc:
            logger.info(
                "compose.tool.schedule_post.rejected",
                session_id=ctx.session_id,
                workspace_id=str(ctx.workspace_id),
                error_type=exc.error_type,
            )
            return _error_result(self.name, exc.detail)
        except Exception:  # noqa: BLE001 — bounded at tool boundary
            logger.exception(
                "compose.tool.schedule_post.failed",
                session_id=ctx.session_id,
                workspace_id=str(ctx.workspace_id),
            )
            return _error_result(self.name, _INTERNAL_ERROR)

        return _success_result(self.name, out, content)


def _success_result(tool_name: str, out: SchedulePostBridgeOutput, content: str) -> ToolResult:
    """Build the card, the session record and the model-facing summary."""
    props: dict[str, Any] = {
        "post_id": out.post_id,
        "scheduled_at": out.scheduled_at.isoformat(),
        "platforms": list(out.platforms),
    }
    accounts = ", ".join(f"{c.platform} {c.name!r}" for c in out.channels)
    status = (
        "was already scheduled earlier (no new post created)"
        if out.already_existed
        else "is scheduled"
    )
    summary = (
        f"Post {out.post_id} {status} for {_local_time(out)} ({out.user_timezone}) "
        f"on {accounts}. A confirmation card is shown to the user."
    )
    return ToolResult(
        tool_use_id="",
        tool_name=tool_name,
        component={
            "id": stable_component_id("schedule-confirmation"),
            "type": "ScheduleConfirmation",
            "props": props,
        },
        tool_result_content=summary,
        scheduled_post=ScheduledPostRecord(
            post_id=out.post_id,
            scheduled_at_utc=out.scheduled_at,
            platforms=list(out.platforms),
            channel_ids=[c.id for c in out.channels],
            excerpt=content.strip()[:_EXCERPT_CHARS],
        ),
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
