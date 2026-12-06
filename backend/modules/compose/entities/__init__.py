"""Compose module — layer 1 (Entities). Pure domain types, zero I/O."""

from __future__ import annotations

from .compose_session import ChatMessage, ChatRole, ComposeSession, SessionStatus
from .exceptions import (
    LLMUpstreamError,
    SessionNotFoundError,
    ToolInvocationError,
    UnknownToolError,
)

__all__ = [
    "ChatMessage",
    "ChatRole",
    "ComposeSession",
    "LLMUpstreamError",
    "SessionNotFoundError",
    "SessionStatus",
    "ToolInvocationError",
    "UnknownToolError",
]
