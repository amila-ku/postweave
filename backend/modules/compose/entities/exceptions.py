"""Domain-level exceptions raised by the compose module.

All inherit from `core.exceptions.DomainError` so the global FastAPI
ProblemDetail handler in `main.py` renders them uniformly.
"""

from __future__ import annotations

from core.exceptions import DomainError, NotFoundError, UpstreamError, ValidationError


class SessionNotFoundError(NotFoundError):
    """Compose session id was not found in Redis (likely TTL-expired)."""

    error_type = "https://postweave.dev/errors/compose/session-not-found"
    title = "Compose session not found"


class LLMUpstreamError(UpstreamError):
    """Anthropic API call failed — rate limit, network, or 5xx."""

    error_type = "https://postweave.dev/errors/compose/llm-upstream"
    title = "LLM upstream error"


class ToolInvocationError(DomainError):
    """A registered tool failed to execute against the provided arguments."""

    status_code = 500
    error_type = "https://postweave.dev/errors/compose/tool-invocation"
    title = "Tool invocation failed"


class UnknownToolError(ValidationError):
    """LLM tried to call a tool name not in the registry."""

    error_type = "https://postweave.dev/errors/compose/unknown-tool"
    title = "Unknown tool requested"
