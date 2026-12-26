"""Unit tests for :class:`RunComposeTurnUseCase`.

We mock the :class:`LLMPort` to yield canned ``LLMEvent``s — including a
tool_use cycle — and assert that the use case produces the expected
AG-UI event sequence and persists the session.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from modules.compose.entities.compose_session import (
    ComposeSession,
    ScheduledPostRecord,
    SessionStatus,
)
from modules.compose.use_cases.ports import (
    ChannelSummary,
    ComposeSessionRepositoryPort,
    LLMErrorEvent,
    LLMEvent,
    LLMPort,
    MessageEnd,
    PostingContextSummary,
    TextDelta,
    ToolContext,
    ToolPort,
    ToolResult,
    ToolUseEnd,
    ToolUseStart,
)
from modules.compose.use_cases.run_compose_turn import (
    RunComposeTurnInput,
    RunComposeTurnUseCase,
)

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


class FakeRepo(ComposeSessionRepositoryPort):
    """In-memory repository — captures every save for assertions."""

    def __init__(self) -> None:
        self.store: dict[str, ComposeSession] = {}
        self.saves: list[ComposeSession] = []

    async def get(self, session_id: str) -> ComposeSession | None:
        return self.store.get(session_id)

    async def save(self, session: ComposeSession) -> None:
        self.store[session.id] = session
        self.saves.append(session)

    async def delete(self, session_id: str) -> None:
        self.store.pop(session_id, None)

    # Turn claims: session_id -> token. ``busy`` pre-claims sessions.
    claims: dict[str, str]

    async def acquire_turn(self, session_id: str, *, ttl_seconds: int) -> str | None:
        claims = self.__dict__.setdefault("claims", {})
        if session_id in claims:
            return None
        claims[session_id] = f"tok-{session_id}"
        return claims[session_id]

    async def release_turn(self, session_id: str, token: str) -> None:
        claims = self.__dict__.setdefault("claims", {})
        if claims.get(session_id) == token:
            del claims[session_id]


class FakeTool(ToolPort):
    """Echoing tool — returns a fixed A2UI component, captures calls."""

    name = "render_platform_picker"
    description = "Mount the platform picker."
    input_schema: dict[str, Any] = {"type": "object"}

    def __init__(self) -> None:
        self.calls: list[tuple[dict[str, Any], ToolContext]] = []

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        self.calls.append((args, ctx))
        return ToolResult(
            tool_use_id="",  # filled in by the use case
            tool_name=self.name,
            component={
                "id": "platform-picker-01",
                "type": "PlatformPicker",
                "props": {"available": ["instagram"], "selected": []},
            },
            tool_result_content='{"ok":true}',
        )


class ScriptedLLM(LLMPort):
    """LLM stub driven by two pre-scripted event sequences.

    ``stream_turn`` yields the first script; ``continue_with_tool_results``
    yields the second.
    """

    def __init__(
        self,
        first_turn: list[LLMEvent],
        second_turn: list[LLMEvent],
    ) -> None:
        self._first = first_turn
        self._second = second_turn
        self.stream_turn_calls = 0
        self.continue_calls = 0
        self.last_tool_results: list[ToolResult] = []
        self.contexts: list[str] = []

    async def stream_turn(
        self,
        session: ComposeSession,
        user_message: str,
        tools: list[dict[str, Any]],
        system_prompt: str,
        context: str = "",
    ) -> AsyncIterator[LLMEvent]:
        self.stream_turn_calls += 1
        self.contexts.append(context)
        for ev in self._first:
            yield ev

    async def continue_with_tool_results(
        self,
        session: ComposeSession,
        tool_results: list[ToolResult],
        tools: list[dict[str, Any]],
        system_prompt: str,
        context: str = "",
    ) -> AsyncIterator[LLMEvent]:
        self.continue_calls += 1
        self.contexts.append(context)
        self.last_tool_results = list(tool_results)
        for ev in self._second:
            yield ev


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def _collect_events(
    use_case: RunComposeTurnUseCase, dto: RunComposeTurnInput
) -> list[dict[str, Any]]:
    """Helper — drain the async generator into a list."""
    events: list[dict[str, Any]] = []
    async for ev in use_case.execute(dto):
        events.append(ev)
    return events


@pytest.mark.asyncio
async def test_turn_with_tool_use_produces_full_agui_sequence(
    fake_user_id, fake_workspace_id
) -> None:
    """Happy path: text → tool_use → tool_result → text → finished."""
    first_turn: list[LLMEvent] = [
        TextDelta(text="Sure — picking platforms.", message_id="m-1"),
        ToolUseStart(tool_use_id="tu-1", tool_name="render_platform_picker"),
        ToolUseEnd(
            tool_use_id="tu-1",
            tool_name="render_platform_picker",
            arguments={"available": ["instagram"]},
        ),
        MessageEnd(message_id="m-1", stop_reason="tool_use"),
    ]
    second_turn: list[LLMEvent] = [
        TextDelta(text="What should it say?", message_id="m-2"),
        MessageEnd(message_id="m-2", stop_reason="end_turn"),
    ]
    llm = ScriptedLLM(first_turn=first_turn, second_turn=second_turn)
    repo = FakeRepo()
    tool = FakeTool()

    uc = RunComposeTurnUseCase(llm=llm, repo=repo, tools=[tool], system_prompt="SYS")

    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id=None,
            message="Help me schedule an Instagram post",
        ),
    )

    types = [e["type"] for e in events]
    # Expected order: RUN_STARTED, TEXT, TOOL_CALL_START, TOOL_CALL_END,
    # TEXT (from the follow-up turn), RUN_FINISHED.
    assert types[0] == "RUN_STARTED"
    assert types[-1] == "RUN_FINISHED"
    assert "TEXT_MESSAGE_CONTENT" in types
    assert "TOOL_CALL_START" in types
    assert "TOOL_CALL_END" in types

    # The tool_use → tool_result loop ran exactly once.
    assert llm.stream_turn_calls == 1
    assert llm.continue_calls == 1
    # Tool got the correct tool_use_id wired in.
    assert llm.last_tool_results
    assert llm.last_tool_results[0].tool_use_id == "tu-1"
    assert llm.last_tool_results[0].tool_name == "render_platform_picker"

    # TOOL_CALL_START payload conforms to A2UI shape.
    tool_call_start = next(e for e in events if e["type"] == "TOOL_CALL_START")
    payload = tool_call_start["payload"]
    assert payload["a2ui_version"] == "0.8"
    assert payload["components"][0]["type"] == "PlatformPicker"
    assert payload["components"][0]["id"] == "platform-picker-01"

    # Session persisted and contains both user and assistant messages.
    assert repo.saves
    final = repo.saves[-1]
    assert final.status == SessionStatus.AWAITING_INPUT
    roles = [m.role for m in final.messages]
    assert "user" in roles and "assistant" in roles
    assert "platform-picker-01" in final.mounted_components


@pytest.mark.asyncio
async def test_unknown_tool_yields_run_error(fake_user_id, fake_workspace_id) -> None:
    """If the LLM requests a tool we did not register, emit ``RUN_ERROR``."""
    first_turn: list[LLMEvent] = [
        ToolUseStart(tool_use_id="tu-x", tool_name="not_a_real_tool"),
        ToolUseEnd(tool_use_id="tu-x", tool_name="not_a_real_tool", arguments={}),
        MessageEnd(message_id=None, stop_reason="tool_use"),
    ]
    llm = ScriptedLLM(first_turn=first_turn, second_turn=[])
    repo = FakeRepo()
    tool = FakeTool()
    uc = RunComposeTurnUseCase(llm=llm, repo=repo, tools=[tool], system_prompt="SYS")

    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id=None,
            message="hi",
        ),
    )
    types = [e["type"] for e in events]
    assert types[0] == "RUN_STARTED"
    assert "RUN_ERROR" in types
    # We do NOT emit RUN_FINISHED after an error.
    assert "RUN_FINISHED" not in types
    # Session was saved in ERROR state.
    assert repo.saves[-1].status == SessionStatus.ERROR


@pytest.mark.asyncio
async def test_text_only_turn_skips_tool_branch(fake_user_id, fake_workspace_id) -> None:
    """A pure-text reply emits TEXT then RUN_FINISHED, no continuation."""
    first_turn: list[LLMEvent] = [
        TextDelta(text="Hi!", message_id="m-1"),
        MessageEnd(message_id="m-1", stop_reason="end_turn"),
    ]
    llm = ScriptedLLM(first_turn=first_turn, second_turn=[])
    repo = FakeRepo()
    uc = RunComposeTurnUseCase(llm=llm, repo=repo, tools=[FakeTool()], system_prompt="SYS")

    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id=None,
            message="hello",
        ),
    )

    assert llm.continue_calls == 0
    types = [e["type"] for e in events]
    assert types[0] == "RUN_STARTED"
    assert types[-1] == "RUN_FINISHED"
    assert "TOOL_CALL_START" not in types


@pytest.mark.asyncio
async def test_existing_session_id_is_loaded_from_repo(fake_user_id, fake_workspace_id) -> None:
    """A supplied session_id is resolved via the repository."""
    pre_existing = ComposeSession(
        id="sess-keep",
        user_id=fake_user_id,
        workspace_id=fake_workspace_id,
    )
    repo = FakeRepo()
    repo.store[pre_existing.id] = pre_existing

    llm = ScriptedLLM(
        first_turn=[
            TextDelta(text="ok", message_id="m"),
            MessageEnd(message_id="m", stop_reason="end_turn"),
        ],
        second_turn=[],
    )
    uc = RunComposeTurnUseCase(llm=llm, repo=repo, tools=[], system_prompt="S")

    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id="sess-keep",
            message="continue",
        ),
    )
    assert events[0]["type"] == "RUN_STARTED"
    # Same session id remained in the store after save.
    assert "sess-keep" in repo.store
    assert repo.store["sess-keep"].messages[-1].role == "assistant"


def _end_turn_llm() -> ScriptedLLM:
    return ScriptedLLM(
        first_turn=[
            TextDelta(text="ok", message_id="m"),
            MessageEnd(message_id="m", stop_reason="end_turn"),
        ],
        second_turn=[],
    )


@pytest.mark.asyncio
async def test_unknown_session_id_yields_session_not_found_error(fake_user_id) -> None:
    """An expired/unknown session_id ends the stream with a coded RUN_ERROR.

    The stream is already open (HTTP 200) when the use case runs, so the
    client learns about it from the event, and can start a new session.
    """
    repo = FakeRepo()
    llm = ScriptedLLM(first_turn=[], second_turn=[])
    uc = RunComposeTurnUseCase(llm=llm, repo=repo, tools=[], system_prompt="S")

    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=None,
            session_id="ghost",
            message="hi",
        ),
    )

    assert len(events) == 1
    assert events[0]["type"] == "RUN_ERROR"
    assert events[0]["code"] == "session_not_found"
    assert llm.stream_turn_calls == 0
    assert repo.store == {}


@pytest.mark.asyncio
async def test_first_turn_reports_new_session_id(fake_user_id, fake_workspace_id) -> None:
    """Without a session_id, RUN_STARTED carries the id of the session it creates."""
    repo = FakeRepo()
    uc = RunComposeTurnUseCase(llm=_end_turn_llm(), repo=repo, tools=[], system_prompt="S")

    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id=None,
            message="hi",
        ),
    )

    session_id = events[0]["session_id"]
    assert events[0]["type"] == "RUN_STARTED"
    assert events[-1] == {
        "type": "RUN_FINISHED",
        "run_id": events[0]["run_id"],
        "session_id": session_id,
    }
    # The reported id is the one persisted, so the next turn can load it.
    assert list(repo.store) == [session_id]


@pytest.mark.asyncio
@pytest.mark.parametrize("owner", ["other_user", "other_workspace"])
async def test_someone_elses_session_is_not_found(
    owner: str, fake_user_id, fake_workspace_id
) -> None:
    """A session owned by another user or workspace is treated as missing."""
    other = uuid4()
    session = ComposeSession(
        id="sess-theirs",
        user_id=other if owner == "other_user" else fake_user_id,
        workspace_id=other if owner == "other_workspace" else fake_workspace_id,
    )
    repo = FakeRepo()
    repo.store[session.id] = session
    uc = RunComposeTurnUseCase(llm=_end_turn_llm(), repo=repo, tools=[], system_prompt="S")

    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id="sess-theirs",
            message="hi",
        ),
    )

    assert [e["type"] for e in events] == ["RUN_ERROR"]
    assert events[0]["code"] == "session_not_found"
    assert session.messages == []


@pytest.mark.asyncio
async def test_tool_execute_failure_yields_run_error(fake_user_id, fake_workspace_id) -> None:
    """If a tool raises, the use case wraps it in ``RUN_ERROR``."""

    class ExplodingTool(FakeTool):
        async def execute(self, args, ctx):  # type: ignore[override]
            raise RuntimeError("nope")

    first_turn: list[LLMEvent] = [
        ToolUseStart(tool_use_id="tu-1", tool_name="render_platform_picker"),
        ToolUseEnd(
            tool_use_id="tu-1",
            tool_name="render_platform_picker",
            arguments={"available": ["x"]},
        ),
        MessageEnd(message_id=None, stop_reason="tool_use"),
    ]
    llm = ScriptedLLM(first_turn=first_turn, second_turn=[])
    repo = FakeRepo()
    uc = RunComposeTurnUseCase(llm=llm, repo=repo, tools=[ExplodingTool()], system_prompt="S")

    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id=None,
            message="hi",
        ),
    )
    types = [e["type"] for e in events]
    assert "RUN_ERROR" in types
    assert "RUN_FINISHED" not in types


@pytest.mark.asyncio
async def test_new_session_is_saved_before_its_id_is_sent(fake_user_id, fake_workspace_id) -> None:
    """By the time RUN_STARTED reaches the client, the session exists in the repo."""
    repo = FakeRepo()
    uc = RunComposeTurnUseCase(llm=_end_turn_llm(), repo=repo, tools=[], system_prompt="S")
    gen = uc.execute(
        RunComposeTurnInput(
            user_id=fake_user_id, workspace_id=fake_workspace_id, session_id=None, message="hi"
        )
    )

    first = await gen.__anext__()
    assert first["type"] == "RUN_STARTED"
    assert first["session_id"] in repo.store
    await gen.aclose()


@pytest.mark.asyncio
async def test_busy_session_rejects_a_second_turn(fake_user_id, fake_workspace_id) -> None:
    """While a turn holds the session, another turn gets turn_in_progress and changes nothing."""
    session = ComposeSession(id="sess-busy", user_id=fake_user_id, workspace_id=fake_workspace_id)
    repo = FakeRepo()
    repo.store[session.id] = session
    assert await repo.acquire_turn(session.id, ttl_seconds=60) is not None  # turn in flight
    llm = _end_turn_llm()
    uc = RunComposeTurnUseCase(llm=llm, repo=repo, tools=[], system_prompt="S")

    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id=session.id,
            message="again",
        ),
    )

    assert [e["type"] for e in events] == ["RUN_ERROR"]
    assert events[0]["code"] == "turn_in_progress"
    assert llm.stream_turn_calls == 0
    assert session.messages == []


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True])
async def test_turn_claim_is_released_after_the_turn(
    fails: bool, fake_user_id, fake_workspace_id
) -> None:
    """The claim is released whether the turn finishes or fails."""
    first_turn = (
        [LLMErrorEvent(message="LLM API error", detail="boom")]
        if fails
        else [
            TextDelta(text="ok", message_id="m"),
            MessageEnd(message_id="m", stop_reason="end_turn"),
        ]
    )
    repo = FakeRepo()
    uc = RunComposeTurnUseCase(
        llm=ScriptedLLM(first_turn=first_turn, second_turn=[]),
        repo=repo,
        tools=[],
        system_prompt="S",
    )

    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id, workspace_id=fake_workspace_id, session_id=None, message="hi"
        ),
    )

    assert events[-1]["type"] == ("RUN_ERROR" if fails else "RUN_FINISHED")
    assert repo.claims == {}


@pytest.mark.asyncio
async def test_llm_error_event_becomes_run_error_with_detail(
    fake_user_id, fake_workspace_id
) -> None:
    """An LLM error (rate limit, bad model id, refusal) reaches the user as RUN_ERROR.

    Regression: building ``LLMUpstreamError`` used to raise a TypeError, which
    surfaced as a generic "Internal error during compose turn".
    """
    llm = ScriptedLLM(
        first_turn=[LLMErrorEvent(message="LLM API error", detail="model not found")],
        second_turn=[],
    )
    repo = FakeRepo()
    uc = RunComposeTurnUseCase(llm=llm, repo=repo, tools=[], system_prompt="S")

    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id=None,
            message="hi",
        ),
    )

    assert events[-1] == {
        "type": "RUN_ERROR",
        "message": "Upstream LLM error",
        "detail": "model not found",
    }


# ---------------------------------------------------------------------------
# Per-turn context and scheduled-post bookkeeping
# ---------------------------------------------------------------------------


class SchedulingTool(ToolPort):
    """Stands in for ``schedule_post``: returns a scheduled-post record."""

    name = "schedule_post"
    description = "Schedule."
    input_schema: dict[str, Any] = {"type": "object"}

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        return ToolResult(
            tool_use_id="",
            tool_name=self.name,
            component={"id": "sc-1", "type": "ScheduleConfirmation", "props": {}},
            tool_result_content="scheduled",
            scheduled_post=ScheduledPostRecord(
                post_id="p1",
                scheduled_at_utc=datetime(2027, 1, 1, tzinfo=UTC),
                platforms=["twitter"],
                channel_ids=["c1"],
                excerpt="hi",
            ),
        )


class SnapshotRepo(FakeRepo):
    """Records (status, scheduled post count) at each save."""

    def __init__(self) -> None:
        super().__init__()
        self.snapshots: list[tuple[SessionStatus, int]] = []

    async def save(self, session: ComposeSession) -> None:
        self.snapshots.append((session.status, len(session.scheduled_posts)))
        await super().save(session)


def _schedule_turns() -> ScriptedLLM:
    return ScriptedLLM(
        first_turn=[
            ToolUseStart(tool_use_id="tu-1", tool_name="schedule_post"),
            ToolUseEnd(tool_use_id="tu-1", tool_name="schedule_post", arguments={}),
            MessageEnd(message_id="m-1", stop_reason="tool_use"),
        ],
        second_turn=[
            TextDelta(text="Done.", message_id="m-2"),
            MessageEnd(message_id="m-2", stop_reason="end_turn"),
        ],
    )


@pytest.mark.asyncio
async def test_turn_context_reaches_every_llm_call(fake_user_id, fake_workspace_id) -> None:
    scheduler = AsyncMock()
    scheduler.get_posting_context = AsyncMock(
        return_value=PostingContextSummary(
            timezone="Asia/Colombo",
            channels=[ChannelSummary(id="c1", platform="twitter", name="@b", is_active=True)],
        )
    )
    llm = _schedule_turns()
    uc = RunComposeTurnUseCase(
        llm=llm,
        repo=FakeRepo(),
        tools=[SchedulingTool()],
        system_prompt="S",
        post_scheduler=scheduler,
        clock=lambda: datetime(2026, 12, 26, 15, 0, tzinfo=UTC),
    )
    await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id=None,
            message="post it",
        ),
    )

    scheduler.get_posting_context.assert_awaited_once_with(fake_workspace_id)
    assert len(llm.contexts) == 2 and llm.contexts[0] == llm.contexts[1]
    assert "2026-12-26T20:30+05:30" in llm.contexts[0]
    assert 'twitter "@b" id=c1' in llm.contexts[0]


@pytest.mark.asyncio
async def test_context_lookup_failure_does_not_fail_the_turn(
    fake_user_id, fake_workspace_id
) -> None:
    scheduler = AsyncMock()
    scheduler.get_posting_context = AsyncMock(side_effect=RuntimeError("db down"))
    llm = _end_turn_llm()
    uc = RunComposeTurnUseCase(
        llm=llm, repo=FakeRepo(), tools=[], system_prompt="S", post_scheduler=scheduler
    )
    events = await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id=None,
            message="hi",
        ),
    )
    assert events[-1]["type"] == "RUN_FINISHED"


@pytest.mark.asyncio
async def test_scheduled_post_is_saved_before_the_turn_finishes(
    fake_user_id, fake_workspace_id
) -> None:
    repo = SnapshotRepo()
    uc = RunComposeTurnUseCase(
        llm=_schedule_turns(), repo=repo, tools=[SchedulingTool()], system_prompt="S"
    )
    await _collect_events(
        uc,
        RunComposeTurnInput(
            user_id=fake_user_id,
            workspace_id=fake_workspace_id,
            session_id=None,
            message="post it",
        ),
    )
    # A save mid-turn (still STREAMING) already carries the record.
    assert (SessionStatus.STREAMING, 1) in repo.snapshots
    assert repo.snapshots[-1] == (SessionStatus.AWAITING_INPUT, 1)
