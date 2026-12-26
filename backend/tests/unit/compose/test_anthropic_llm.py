"""Unit tests for the Anthropic adapter's handling of thinking and refusals."""

from __future__ import annotations

from types import SimpleNamespace as NS
from typing import Any
from uuid import uuid4

import pytest

from modules.compose.entities.compose_session import ComposeSession
from modules.compose.entities.exceptions import LLMUpstreamError
from modules.compose.interface_adapters.anthropic_llm import AnthropicLLM, _final_message_blocks
from modules.compose.use_cases.ports import LLMErrorEvent, ToolResult


def test_final_message_blocks_keep_thinking_in_order() -> None:
    """Thinking blocks (even with empty text) are replayed unchanged, in order."""
    msg = NS(
        content=[
            NS(type="thinking", thinking="", signature="sig-1"),
            NS(type="redacted_thinking", data="opaque"),
            NS(type="text", text="Picking platforms."),
            NS(type="tool_use", id="tu-1", name="render_platform_picker", input={"a": 1}),
        ]
    )
    assert _final_message_blocks(msg) == [
        {"type": "thinking", "thinking": "", "signature": "sig-1"},
        {"type": "redacted_thinking", "data": "opaque"},
        {"type": "text", "text": "Picking platforms."},
        {"type": "tool_use", "id": "tu-1", "name": "render_platform_picker", "input": {"a": 1}},
    ]


class _FakeStream:
    """Async context manager + iterator standing in for ``messages.stream``."""

    def __init__(self, events: list[Any], final: Any) -> None:
        self._events = events
        self._final = final

    async def __aenter__(self) -> _FakeStream:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    def __aiter__(self) -> _FakeStream:
        self._it = iter(self._events)
        return self

    async def __anext__(self) -> Any:
        try:
            return next(self._it)
        except StopIteration:
            raise StopAsyncIteration from None

    async def get_final_message(self) -> Any:
        return self._final


class _FakeClient:
    def __init__(self, *streams: _FakeStream) -> None:
        self._streams = list(streams)
        self.calls: list[dict[str, Any]] = []
        self.messages = self

    def stream(self, **kwargs: Any) -> _FakeStream:
        self.calls.append(kwargs)
        return self._streams.pop(0)


def _session() -> ComposeSession:
    return ComposeSession(id="s", user_id=uuid4(), workspace_id=uuid4())


def _tool_use_turn() -> _FakeStream:
    final = NS(
        content=[
            NS(type="thinking", thinking="", signature="sig-1"),
            NS(type="tool_use", id="tu-1", name="preview_post", input={}),
        ],
        stop_details=None,
    )
    events = [
        NS(type="message_start", message=NS(id="m-1")),
        NS(type="message_delta", delta=NS(stop_reason="tool_use")),
        NS(type="message_stop"),
    ]
    return _FakeStream(events, final)


def _end_turn(stop_reason: str = "end_turn", category: str | None = None) -> _FakeStream:
    final = NS(content=[], stop_details=NS(type="refusal", category=category) if category else None)
    events = [
        NS(type="message_start", message=NS(id="m-2")),
        NS(type="message_delta", delta=NS(stop_reason=stop_reason)),
        NS(type="message_stop"),
    ]
    return _FakeStream(events, final)


async def _drain(gen: Any) -> list[Any]:
    return [ev async for ev in gen]


@pytest.mark.asyncio
async def test_tool_results_are_sent_after_the_thinking_blocks() -> None:
    """The follow-up request replays the assistant turn with its thinking block."""
    client = _FakeClient(_tool_use_turn(), _end_turn())
    llm = AnthropicLLM(client=client, model="claude-haiku-5-5")  # type: ignore[arg-type]

    await _drain(llm.stream_turn(_session(), "hi", tools=[], system_prompt="S"))
    result = ToolResult(
        tool_use_id="tu-1", tool_name="preview_post", component=None, tool_result_content="ok"
    )
    await _drain(llm.continue_with_tool_results(_session(), [result], tools=[], system_prompt="S"))

    assistant = client.calls[1]["messages"][-2]
    assert assistant["role"] == "assistant"
    assert assistant["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig-1"}
    assert client.calls[0]["max_tokens"] >= 16000


@pytest.mark.asyncio
async def test_refusal_ends_the_turn_with_a_readable_error() -> None:
    """``stop_reason: refusal`` becomes an error, not a silent empty reply."""
    llm = AnthropicLLM(client=_FakeClient(_end_turn("refusal", "cyber")), model="m")  # type: ignore[arg-type]
    events: list[Any] = []
    with pytest.raises(LLMUpstreamError, match="declined"):
        async for ev in llm.stream_turn(_session(), "hi", tools=[], system_prompt="S"):
            events.append(ev)
    assert isinstance(events[-1], LLMErrorEvent)
    assert "declined" in (events[-1].detail or "")


def test_max_tokens_comes_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """ANTHROPIC_MAX_TOKENS sets the cap, for models with a smaller output limit."""
    from core.config import Settings
    from modules.compose.frameworks import dependencies

    assert Settings.model_fields["anthropic_max_tokens"].default == 16000
    monkeypatch.setattr(dependencies.settings, "anthropic_max_tokens", 4096)
    llm = dependencies.get_llm()
    assert llm._max_tokens == 4096  # type: ignore[attr-defined]  # noqa: SLF001


@pytest.mark.asyncio
async def test_turn_context_is_a_second_uncached_system_block() -> None:
    """The constant prompt stays cached; the per-turn context follows it uncached."""
    client = _FakeClient(_tool_use_turn(), _end_turn(), _end_turn())
    llm = AnthropicLLM(client=client, model="claude-haiku-5-5")  # type: ignore[arg-type]

    await _drain(llm.stream_turn(_session(), "hi", tools=[], system_prompt="S", context="CTX"))
    result = ToolResult(
        tool_use_id="tu-1", tool_name="preview_post", component=None, tool_result_content="ok"
    )
    await _drain(
        llm.continue_with_tool_results(
            _session(), [result], tools=[], system_prompt="S", context="CTX"
        )
    )
    for call in client.calls[:2]:
        assert call["system"] == [
            {"type": "text", "text": "S", "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": "CTX"},
        ]

    await _drain(llm.stream_turn(_session(), "hi", tools=[], system_prompt="S"))
    assert len(client.calls[2]["system"]) == 1  # no empty context block
