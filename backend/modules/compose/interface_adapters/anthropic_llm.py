"""Anthropic SDK implementation of :class:`LLMPort` — Layer 3.

Uses ``anthropic.AsyncAnthropic`` with ``messages.stream(...)`` and tool use.
Prompt caching (``cache_control: {"type": "ephemeral"}``) is applied to the
system prompt and the last tool definition so the long, stable preambles
are cached on Anthropic's side across turns.

The adapter translates the SDK's raw streaming events into the adapter-
agnostic :class:`LLMEvent` union the use case consumes. We maintain an
internal mirror of the assistant's message blocks for the current turn so
that follow-up tool-result turns can include the model's prior tool_use
blocks as required by the API contract.

Models with thinking on by default (Claude Haiku 5.5 and later) return
``thinking`` blocks; those are replayed unchanged with the tool results,
and they count toward ``max_tokens``.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import anthropic
from anthropic import AsyncAnthropic
from anthropic.types import TextBlockParam

from core.telemetry import get_logger

from ..entities.compose_session import ComposeSession
from ..entities.exceptions import LLMUpstreamError
from ..use_cases.ports import (
    LLMErrorEvent,
    LLMEvent,
    LLMPort,
    MessageEnd,
    TextDelta,
    ToolResult,
    ToolUseDelta,
    ToolUseEnd,
    ToolUseStart,
)

logger = get_logger(__name__)

# Thinking counts toward this cap; leave room for it on top of the reply.
_DEFAULT_MAX_TOKENS = 16000


class AnthropicLLM(LLMPort):
    """Anthropic-backed streaming LLM with tool use + prompt caching."""

    def __init__(
        self,
        client: AsyncAnthropic,
        *,
        model: str,
        max_tokens: int = _DEFAULT_MAX_TOKENS,
    ) -> None:
        """Wire the adapter with its SDK client and model id."""
        self._client = client
        self._model = model
        self._max_tokens = max_tokens
        # Per-instance buffer of the in-flight assistant message blocks, so
        # `continue_with_tool_results` can re-attach the model's tool_use
        # blocks (required by the API) when sending tool_result blocks back.
        self._last_assistant_blocks: list[dict[str, Any]] = []
        # Mirror of the running message list the model has seen so far in
        # this turn (user + assistant blocks). Used when continuing.
        self._running_messages: list[dict[str, Any]] = []

    # -- LLMPort --------------------------------------------------------------

    async def stream_turn(
        self,
        session: ComposeSession,
        user_message: str,
        tools: list[dict[str, Any]],
        system_prompt: str,
        context: str = "",
    ) -> AsyncIterator[LLMEvent]:
        """Start a fresh assistant turn from `user_message`.

        Builds the full message history from ``session`` (everything prior
        to the new user message), appends the new user turn, and streams
        the model's response.
        """
        prior = _build_history_from_session(session)
        prior.append({"role": "user", "content": user_message})
        self._running_messages = list(prior)
        async for ev in self._stream(
            messages=self._running_messages,
            tools=tools,
            system_prompt=system_prompt,
            context=context,
        ):
            yield ev

    async def continue_with_tool_results(
        self,
        session: ComposeSession,
        tool_results: list[ToolResult],
        tools: list[dict[str, Any]],
        system_prompt: str,
        context: str = "",
    ) -> AsyncIterator[LLMEvent]:
        """Send tool_result blocks back to the model and stream the follow-up.

        We re-attach the model's prior assistant message (with its tool_use
        blocks) before appending a user message that contains the
        tool_result blocks, as required by Anthropic's API.
        """
        if self._last_assistant_blocks:
            self._running_messages.append(
                {"role": "assistant", "content": list(self._last_assistant_blocks)}
            )
        self._running_messages.append(
            {
                "role": "user",
                "content": [_tool_result_block(r) for r in tool_results],
            }
        )
        # Reset for the next turn's accumulator.
        self._last_assistant_blocks = []
        async for ev in self._stream(
            messages=self._running_messages,
            tools=tools,
            system_prompt=system_prompt,
            context=context,
        ):
            yield ev

    # -- internals ------------------------------------------------------------

    async def _stream(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        system_prompt: str,
        context: str = "",
    ) -> AsyncIterator[LLMEvent]:
        """Open a single SDK stream and translate events into ``LLMEvent``."""
        cached_system: list[TextBlockParam] = [
            {
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"},
            }
        ]
        if context:
            # Changes every turn (clock, accounts): after the cache breakpoint so
            # the constant prompt and tools stay cached.
            cached_system.append({"type": "text", "text": context})
        cached_tools = _with_tool_cache_control(tools)

        # Track in-flight tool_use blocks: index -> {id, name, json_chunks}.
        in_flight: dict[int, dict[str, Any]] = {}
        # Track in-flight text blocks: index -> chunks.
        text_blocks: dict[int, list[str]] = {}
        # The model's message_id for this turn (first MessageStart event).
        message_id: str | None = None
        stop_reason: str | None = None
        refusal_category: str | None = None

        try:
            async with self._client.messages.stream(
                model=self._model,
                max_tokens=self._max_tokens,
                system=cached_system,
                tools=cached_tools,
                messages=messages,
            ) as stream:
                async for event in stream:
                    et = getattr(event, "type", None)

                    if et == "message_start":
                        msg = getattr(event, "message", None)
                        if msg is not None:
                            message_id = getattr(msg, "id", None)

                    elif et == "content_block_start":
                        block = getattr(event, "content_block", None)
                        index = int(getattr(event, "index", -1))
                        bt = getattr(block, "type", None) if block is not None else None
                        if bt == "tool_use":
                            tu_id = getattr(block, "id", "") or ""
                            tu_name = getattr(block, "name", "") or ""
                            in_flight[index] = {
                                "id": tu_id,
                                "name": tu_name,
                                "chunks": [],
                            }
                            yield ToolUseStart(tool_use_id=tu_id, tool_name=tu_name)
                        elif bt == "text":
                            text_blocks[index] = []

                    elif et == "content_block_delta":
                        delta = getattr(event, "delta", None)
                        dt = getattr(delta, "type", None) if delta is not None else None
                        index = int(getattr(event, "index", -1))
                        if dt == "text_delta":
                            chunk = getattr(delta, "text", "") or ""
                            text_blocks.setdefault(index, []).append(chunk)
                            yield TextDelta(text=chunk, message_id=message_id)
                        elif dt == "input_json_delta":
                            partial = getattr(delta, "partial_json", "") or ""
                            tu = in_flight.get(index)
                            if tu is not None:
                                tu["chunks"].append(partial)
                                yield ToolUseDelta(tool_use_id=tu["id"], partial_json=partial)

                    elif et == "content_block_stop":
                        index = int(getattr(event, "index", -1))
                        if index in in_flight:
                            tu = in_flight.pop(index)
                            raw = "".join(tu["chunks"]) or "{}"
                            try:
                                args = json.loads(raw)
                            except json.JSONDecodeError:
                                args = {}
                            yield ToolUseEnd(
                                tool_use_id=tu["id"],
                                tool_name=tu["name"],
                                arguments=args,
                            )

                    elif et == "message_delta":
                        delta = getattr(event, "delta", None)
                        sr = getattr(delta, "stop_reason", None) if delta else None
                        if sr is not None:
                            stop_reason = sr

                    elif et == "message_stop":
                        # Capture the assembled assistant blocks so a
                        # follow-up `continue_with_tool_results` call can
                        # re-attach them when posting tool_results back.
                        try:
                            final_msg = await stream.get_final_message()
                        except Exception:  # noqa: BLE001 — non-fatal
                            final_msg = None
                        self._last_assistant_blocks = (
                            _final_message_blocks(final_msg) if final_msg else []
                        )
                        details = getattr(final_msg, "stop_details", None)
                        refusal_category = getattr(details, "category", None)

        except anthropic.APIStatusError as exc:
            logger.warning(
                "compose.llm.api_status_error",
                status=getattr(exc, "status_code", None),
                error=str(exc),
            )
            yield LLMErrorEvent(message="LLM API error", detail=str(exc))
            raise LLMUpstreamError(f"Anthropic API error: {exc}") from exc
        except anthropic.APIConnectionError as exc:
            logger.warning("compose.llm.connection_error", error=str(exc))
            yield LLMErrorEvent(message="LLM connection error", detail=str(exc))
            raise LLMUpstreamError(f"Anthropic connection error: {exc}") from exc
        except anthropic.APIError as exc:
            logger.warning("compose.llm.api_error", error=str(exc))
            yield LLMErrorEvent(message="LLM error", detail=str(exc))
            raise LLMUpstreamError(f"Anthropic error: {exc}") from exc

        if stop_reason == "refusal":
            # A safety classifier declined the request (HTTP 200). There is no
            # answer to show, so end the turn with an error the user can read.
            logger.info("compose.llm.refusal", category=refusal_category)
            detail = "The model declined this request. Try rephrasing it."
            yield LLMErrorEvent(message="Request declined", detail=detail)
            raise LLMUpstreamError(detail)

        yield MessageEnd(message_id=message_id, stop_reason=stop_reason)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_history_from_session(session: ComposeSession) -> list[dict[str, Any]]:
    """Render the persisted chat history as Anthropic messages.

    Only user/assistant text messages are forwarded — components mounted via
    tool calls live in the frontend session; the LLM does not need them to
    continue the conversation. System messages are excluded (the system
    prompt is passed via the ``system`` kwarg).
    """
    out: list[dict[str, Any]] = []
    for m in session.messages:
        if m.role not in ("user", "assistant"):
            continue
        if not m.content:
            continue
        out.append({"role": m.role, "content": m.content})
    return out


def _with_tool_cache_control(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return tools with ``cache_control`` set on the last entry.

    Anthropic's prompt-caching contract caches the prefix up to and
    including the marked block, so marking only the final tool is enough.
    """
    if not tools:
        return tools
    decorated: list[dict[str, Any]] = []
    last_idx = len(tools) - 1
    for i, t in enumerate(tools):
        if i == last_idx:
            decorated.append({**t, "cache_control": {"type": "ephemeral"}})
        else:
            decorated.append(t)
    return decorated


def _tool_result_block(result: ToolResult) -> dict[str, Any]:
    """Render a :class:`ToolResult` as a single tool_result content block."""
    block: dict[str, Any] = {
        "type": "tool_result",
        "tool_use_id": result.tool_use_id,
        "content": result.tool_result_content,
    }
    if result.is_error:
        block["is_error"] = True
    return block


def _final_message_blocks(final_msg: Any) -> list[dict[str, Any]]:
    """Extract the assistant content blocks from a finalised SDK message.

    We re-serialise to plain dicts so the saved state stays JSON-friendly
    and so we don't accidentally hold references to SDK objects.
    """
    content = getattr(final_msg, "content", None) or []
    blocks: list[dict[str, Any]] = []
    for b in content:
        bt = getattr(b, "type", None)
        if bt == "thinking":
            # Replayed unchanged (signature included) with the tool results;
            # the text is empty by default and must still be kept.
            blocks.append(
                {
                    "type": "thinking",
                    "thinking": getattr(b, "thinking", "") or "",
                    "signature": getattr(b, "signature", "") or "",
                }
            )
        elif bt == "redacted_thinking":
            blocks.append({"type": "redacted_thinking", "data": getattr(b, "data", "") or ""})
        elif bt == "text":
            blocks.append({"type": "text", "text": getattr(b, "text", "") or ""})
        elif bt == "tool_use":
            blocks.append(
                {
                    "type": "tool_use",
                    "id": getattr(b, "id", "") or "",
                    "name": getattr(b, "name", "") or "",
                    "input": getattr(b, "input", {}) or {},
                }
            )
    return blocks
