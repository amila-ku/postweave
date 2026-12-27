"""Compose session domain entities (layer 1 — pure, no I/O imports).

Sessions are persisted to Redis with a 24h TTL — they hold the rolling
chat history plus the live A2UI components mounted in the conversation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any, Literal
from uuid import UUID

ChatRole = Literal["user", "assistant", "system"]

# How many scheduled posts a session remembers (oldest dropped first).
_MAX_SCHEDULED_POSTS = 20


class SessionStatus(str, Enum):
    """Lifecycle state of a compose session."""

    IDLE = "idle"
    STREAMING = "streaming"
    AWAITING_INPUT = "awaiting_input"
    ERROR = "error"


@dataclass
class ChatMessage:
    """A single message in a compose conversation.

    `component_ids` lists A2UI components mounted underneath this message
    so the frontend can re-hydrate the bubble after a refresh.
    """

    id: str
    role: ChatRole
    content: str
    created_at: datetime
    component_ids: list[str] = field(default_factory=list)


@dataclass
class ScheduledPostRecord:
    """A post the agent scheduled in this conversation.

    Kept on the session and shown to the model every turn, because the chat
    history the model sees carries text only, not earlier tool calls.
    """

    post_id: str
    scheduled_at_utc: datetime
    platforms: list[str]
    channel_ids: list[str]
    excerpt: str


@dataclass
class ComposeSession:
    """A user's compose conversation with the Claude-powered agent.

    The session is the unit of persistence: messages are appended,
    components are mounted via tool calls, and the whole object is
    saved back to Redis on each turn.
    """

    id: str
    user_id: UUID
    workspace_id: UUID | None
    messages: list[ChatMessage] = field(default_factory=list)
    mounted_components: dict[str, dict[str, Any]] = field(default_factory=dict)
    status: SessionStatus = SessionStatus.IDLE
    scheduled_posts: list[ScheduledPostRecord] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def append_message(self, message: ChatMessage) -> None:
        """Append a message and refresh `updated_at`."""
        self.messages.append(message)
        self.updated_at = datetime.now(UTC)

    def mount_component(self, component_id: str, type_: str, props: dict[str, Any]) -> None:
        """Register an A2UI component as mounted in the conversation."""
        self.mounted_components[component_id] = {"type": type_, "props": props}
        self.updated_at = datetime.now(UTC)

    def latest_component_id(self, type_: str) -> str | None:
        """Return the id of the most recently mounted ``type_`` card, if any."""
        return next(
            (
                cid
                for cid, record in reversed(self.mounted_components.items())
                if record.get("type") == type_
            ),
            None,
        )

    def update_component_props(
        self, component_id: str, props: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Replace props for a mounted component. Returns updated record or None."""
        record = self.mounted_components.get(component_id)
        if record is None:
            return None
        record["props"] = props
        self.updated_at = datetime.now(UTC)
        return record

    def record_scheduled_post(self, record: ScheduledPostRecord) -> None:
        """Remember a scheduled post (replacing any earlier record of the same post)."""
        self.scheduled_posts = [p for p in self.scheduled_posts if p.post_id != record.post_id]
        self.scheduled_posts.append(record)
        del self.scheduled_posts[:-_MAX_SCHEDULED_POSTS]
        self.updated_at = datetime.now(UTC)
