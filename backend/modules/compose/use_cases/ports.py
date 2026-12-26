"""Abstract output ports for the compose use cases (layer 2).

Following the Dependency Inversion Principle: use cases depend only on
these abstractions; concrete implementations live in `interface_adapters/`
and are injected by the FastAPI `Depends()` wiring in `frameworks/dependencies.py`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from ..entities.compose_session import ComposeSession, ScheduledPostRecord

# ---------------------------------------------------------------------------
# LLM streaming events — adapter-agnostic shape the use case consumes
# ---------------------------------------------------------------------------


@dataclass
class TextDelta:
    """An incremental chunk of assistant text."""

    text: str
    message_id: str | None = None


@dataclass
class ToolUseStart:
    """LLM has begun emitting a tool_use block."""

    tool_use_id: str
    tool_name: str


@dataclass
class ToolUseDelta:
    """Incremental JSON arguments for an in-flight tool_use block."""

    tool_use_id: str
    partial_json: str


@dataclass
class ToolUseEnd:
    """LLM completed a tool_use block with final parsed arguments."""

    tool_use_id: str
    tool_name: str
    arguments: dict[str, Any]


@dataclass
class MessageEnd:
    """LLM finished the assistant message. `stop_reason` is the SDK value."""

    message_id: str | None
    stop_reason: str | None


@dataclass
class LLMErrorEvent:
    """An error surfaced from the LLM stream."""

    message: str
    detail: str | None = None


LLMEvent = TextDelta | ToolUseStart | ToolUseDelta | ToolUseEnd | MessageEnd | LLMErrorEvent
"""Discriminated union of events yielded by `LLMPort.stream_turn`."""


# ---------------------------------------------------------------------------
# Tool plumbing
# ---------------------------------------------------------------------------


@dataclass
class ToolContext:
    """Per-invocation context passed to every tool's `execute()`."""

    user_id: UUID
    workspace_id: UUID | None
    session_id: str


@dataclass
class ToolResult:
    """Outcome of a tool invocation.

    `component` is the A2UI component dict (id/type/props) to mount; if
    `None`, the tool produced no UI (e.g. a server-side mutation only).
    `tool_result_content` is what gets sent back to the LLM in the next
    turn as the tool_result block content.
    """

    tool_use_id: str
    tool_name: str
    component: dict[str, Any] | None
    tool_result_content: str | list[dict[str, Any]]
    is_error: bool = False
    scheduled_post: ScheduledPostRecord | None = None
    """Set by ``schedule_post`` on success so the turn records it on the session."""


# ---------------------------------------------------------------------------
# Abstract ports
# ---------------------------------------------------------------------------


class LLMPort(ABC):
    """Streaming LLM port. The Anthropic adapter is the canonical implementation."""

    @abstractmethod
    def stream_turn(
        self,
        session: ComposeSession,
        user_message: str,
        tools: list[dict[str, Any]],
        system_prompt: str,
        context: str = "",
    ) -> AsyncIterator[LLMEvent]:
        """Stream a single agent turn.

        ``context`` is per-turn text (current time, accounts…) sent after the
        system prompt. It changes every turn, so it must not be cached with it.

        Implementations must transparently handle tool-use loops with the
        LLM, yielding `LLMEvent`s in the order the use case can consume.
        """

    @abstractmethod
    async def continue_with_tool_results(
        self,
        session: ComposeSession,
        tool_results: list[ToolResult],
        tools: list[dict[str, Any]],
        system_prompt: str,
        context: str = "",
    ) -> AsyncIterator[LLMEvent]:
        """Send tool_result blocks back to the model and stream the follow-up turn."""


class ComposeSessionRepositoryPort(ABC):
    """Persists `ComposeSession`s. Redis-backed in production (TTL 24h)."""

    @abstractmethod
    async def get(self, session_id: str) -> ComposeSession | None:
        """Return the session or None if missing/expired."""

    @abstractmethod
    async def save(self, session: ComposeSession) -> None:
        """Persist the session and refresh its TTL."""

    @abstractmethod
    async def delete(self, session_id: str) -> None:
        """Remove the session immediately (idempotent)."""

    @abstractmethod
    async def acquire_turn(self, session_id: str, *, ttl_seconds: int) -> str | None:
        """Claim the session for one turn; return a release token, or None if busy.

        The claim expires after ``ttl_seconds`` so a crashed turn can't
        block the session forever.
        """

    @abstractmethod
    async def release_turn(self, session_id: str, token: str) -> None:
        """Release a claim taken with :meth:`acquire_turn` (no-op if expired)."""


class ToolPort(ABC):
    """A single compose-time tool the LLM can invoke.

    Implementations declare their Anthropic tool-use schema and execute
    the side effects when the model calls them.
    """

    name: str
    description: str
    input_schema: dict[str, Any]

    @abstractmethod
    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Run the tool. Must never raise — return a `ToolResult` with `is_error=True`."""


# ---------------------------------------------------------------------------
# Cross-module bridge port — keeps compose from importing posts directly
# ---------------------------------------------------------------------------


@dataclass
class SchedulePostBridgeInput:
    """Input DTO for the schedule-post bridge — plain data only.

    ``workspace_id`` and ``user_id`` come from the authenticated token, never
    from the model. ``scheduled_at`` must be timezone-aware.
    """

    workspace_id: UUID
    user_id: UUID
    session_id: str
    platforms: list[str]
    content: str
    scheduled_at: datetime
    platform_overrides: dict[str, str] = field(default_factory=dict)
    channel_ids: list[str] = field(default_factory=list)
    media_asset_ids: list[str] = field(default_factory=list)


@dataclass
class ChannelSummary:
    """A connected account, as the compose module sees it."""

    id: str
    platform: str
    name: str
    is_active: bool


@dataclass
class SchedulePostBridgeOutput:
    """Result returned by the schedule-post bridge."""

    post_id: str
    scheduled_at: datetime
    user_timezone: str
    platforms: list[str]
    channels: list[ChannelSummary]
    already_existed: bool = False


@dataclass
class PostingContextSummary:
    """What the workspace can post to: its timezone and accounts."""

    timezone: str
    channels: list[ChannelSummary]


class PostSchedulerPort(ABC):
    """Bridge to the posts module (create-and-schedule, posting context).

    The concrete ``post_scheduler_bridge.py`` adapter is the only compose file
    outside the DI wiring (``frameworks/dependencies.py``) that imports the
    posts module. Errors it raises are ``DomainError``
    subclasses whose ``detail`` is safe to show the user.
    """

    @abstractmethod
    async def create_and_schedule(
        self, input_dto: SchedulePostBridgeInput
    ) -> SchedulePostBridgeOutput:
        """Create a post and schedule it, atomically, to the resolved accounts."""

    @abstractmethod
    async def get_posting_context(self, workspace_id: UUID) -> PostingContextSummary:
        """Return the workspace's timezone and connected accounts."""
