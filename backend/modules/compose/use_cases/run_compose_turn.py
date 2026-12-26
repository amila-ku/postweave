"""Orchestrates a single compose turn: user message → LLM → AG-UI events.

The use case is an async generator: each value yielded is an AG-UI event
dict ready for `EventSourceResponse` to serialise. The framework layer
(`router.py`) simply iterates and forwards events to the client.

Tool-use loop:
  1. LLM streams text + maybe one or more tool_use blocks.
  2. For each completed tool_use, invoke the matching `ToolPort` and
     ALSO emit a `TOOL_CALL_START` AG-UI event so the frontend mounts
     the card immediately.
  3. Once the model stops with `stop_reason == "tool_use"`, feed the
     tool_results back via `continue_with_tool_results()` and keep
     streaming until the LLM returns a non-tool_use stop_reason.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from core.telemetry import get_logger

from ..entities.compose_session import (
    ChatMessage,
    ComposeSession,
    ScheduledPostRecord,
    SessionStatus,
)
from ..entities.exceptions import (
    LLMUpstreamError,
    SessionNotFoundError,
    ToolInvocationError,
    UnknownToolError,
)
from .ports import (
    ComposeSessionRepositoryPort,
    LLMErrorEvent,
    LLMEvent,
    LLMPort,
    MessageEnd,
    PostingContextSummary,
    PostSchedulerPort,
    TextDelta,
    ToolContext,
    ToolPort,
    ToolResult,
    ToolUseDelta,
    ToolUseEnd,
    ToolUseStart,
)
from .system_prompt import build_turn_context

logger = get_logger(__name__)

# How long one turn may hold its session; a crashed turn frees it after this.
_TURN_CLAIM_TTL_SECONDS = 300


@dataclass
class RunComposeTurnInput:
    """Input DTO for `RunComposeTurnUseCase.execute()`."""

    user_id: UUID
    workspace_id: UUID | None
    session_id: str | None
    message: str
    session_state: dict[str, Any] | None = None


class RunComposeTurnUseCase:
    """Central orchestrator for a single compose turn.

    Constructor takes only abstractions — concrete adapters are wired in
    `frameworks/dependencies.py`.
    """

    def __init__(
        self,
        llm: LLMPort,
        repo: ComposeSessionRepositoryPort,
        tools: list[ToolPort],
        system_prompt: str,
        post_scheduler: PostSchedulerPort | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """Wire the use case with its ports.

        Args:
            llm: Streaming model port.
            repo: Session persistence.
            tools: Tools the model may call.
            system_prompt: Constant (cacheable) instructions.
            post_scheduler: Source of the workspace's timezone and accounts for
                the per-turn context; ``None`` leaves them out.
            clock: Returns the current UTC time (injectable for tests).
        """
        self._llm = llm
        self._repo = repo
        self._tools: dict[str, ToolPort] = {t.name: t for t in tools}
        self._system_prompt = system_prompt
        self._post_scheduler = post_scheduler
        self._clock = clock

    # -- public API ---------------------------------------------------------

    async def execute(self, input_dto: RunComposeTurnInput) -> AsyncIterator[dict[str, Any]]:
        """Run a single turn. Yields AG-UI event dicts.

        Async-generator method — call as ``async for ev in uc.execute(dto): ...``.
        """
        # Lazy import to avoid layer-2 → layer-3 cycle at module load.
        from ..interface_adapters import agui_emitter as emit

        run_id = str(uuid4())
        try:
            session = await self._load_or_create(input_dto)
        except SessionNotFoundError as exc:
            # Expired (Redis TTL) or unknown id: tell the client so it can
            # start a new session instead of showing a generic error.
            yield emit.build_run_error(
                "Compose session not found", detail=exc.detail, code=emit.SESSION_NOT_FOUND
            )
            return
        if not input_dto.session_id:
            # Persist a new session before its id is sent to the client, so
            # a follow-up request with that id always finds it.
            await self._repo.save(session)

        # One turn at a time per session: a retry or a second tab must not
        # run alongside a turn that is still in progress.
        token = await self._repo.acquire_turn(session.id, ttl_seconds=_TURN_CLAIM_TTL_SECONDS)
        if token is None:
            yield emit.build_run_error(
                "Still working on your previous message",
                detail="Wait for the current reply to finish, then try again.",
                code=emit.TURN_IN_PROGRESS,
            )
            return
        try:
            async for event in self._run_turn(session, input_dto, run_id):
                yield event
        finally:
            await self._repo.release_turn(session.id, token)

    async def _run_turn(
        self, session: ComposeSession, input_dto: RunComposeTurnInput, run_id: str
    ) -> AsyncIterator[dict[str, Any]]:
        """Run the turn on a session this request has claimed."""
        from ..interface_adapters import agui_emitter as emit

        session.status = SessionStatus.STREAMING
        self._append_user_message(session, input_dto.message)

        # Carries the session id so a client on its first turn learns the
        # server-assigned id; it sends it back on every later turn.
        yield emit.build_run_started(run_id, session_id=session.id)

        ctx = ToolContext(
            user_id=input_dto.user_id,
            workspace_id=input_dto.workspace_id,
            session_id=session.id,
        )
        tool_schemas = self._build_tool_schemas()
        context = await self._build_context(session, input_dto.workspace_id)

        try:
            async for event in self._drive_until_stop(
                session=session,
                ctx=ctx,
                tool_schemas=tool_schemas,
                user_message=input_dto.message,
                context=context,
            ):
                yield event
        except LLMUpstreamError as exc:
            session.status = SessionStatus.ERROR
            yield emit.build_run_error("Upstream LLM error", detail=exc.detail)
            await self._repo.save(session)
            return
        except ToolInvocationError as exc:
            session.status = SessionStatus.ERROR
            yield emit.build_run_error("Tool invocation failed", detail=exc.detail)
            await self._repo.save(session)
            return
        except UnknownToolError as exc:
            session.status = SessionStatus.ERROR
            yield emit.build_run_error("Unknown tool", detail=exc.detail)
            await self._repo.save(session)
            return
        except Exception as exc:  # noqa: BLE001 — bound to RUN_ERROR
            logger.exception("compose.turn.unhandled", error=str(exc))
            session.status = SessionStatus.ERROR
            yield emit.build_run_error("Internal error during compose turn")
            await self._repo.save(session)
            return

        session.status = SessionStatus.AWAITING_INPUT
        await self._repo.save(session)
        yield emit.build_run_finished(run_id, session_id=session.id)

    # -- internals ----------------------------------------------------------

    async def _drive_until_stop(
        self,
        *,
        session: ComposeSession,
        ctx: ToolContext,
        tool_schemas: list[dict[str, Any]],
        user_message: str,
        context: str,
    ) -> AsyncIterator[dict[str, Any]]:
        """Drive the LLM/tool-use loop, yielding AG-UI events as we go.

        Each iteration represents one model turn. We keep looping while
        the model keeps emitting tool_use blocks.
        """
        from ..interface_adapters import agui_emitter as emit

        # First turn — bootstrap with the new user message.
        stream: AsyncIterator[LLMEvent] = self._llm.stream_turn(
            session=session,
            user_message=user_message,
            tools=tool_schemas,
            system_prompt=self._system_prompt,
            context=context,
        )

        assistant_message_id: str | None = None
        assistant_buffer: list[str] = []
        component_ids_for_message: list[str] = []
        pending_tool_results: list[ToolResult] = []
        stop_reason: str | None = None

        while True:
            async for ev in stream:
                if isinstance(ev, TextDelta):
                    assistant_message_id = ev.message_id or assistant_message_id
                    assistant_buffer.append(ev.text)
                    yield emit.build_text_message_content(
                        delta=ev.text, message_id=assistant_message_id
                    )

                elif isinstance(ev, ToolUseStart):
                    # Nothing to emit yet — wait for ToolUseEnd which has args.
                    logger.info(
                        "compose.tool_use.start",
                        tool=ev.tool_name,
                        tool_use_id=ev.tool_use_id,
                    )

                elif isinstance(ev, ToolUseDelta):
                    # Partial JSON args — we don't surface partial component
                    # state to the client; we wait until args are complete.
                    continue

                elif isinstance(ev, ToolUseEnd):
                    result = await self._invoke_tool(ev, ctx)
                    pending_tool_results.append(result)
                    if result.scheduled_post is not None:
                        await self._remember_scheduled_post(session, result.scheduled_post)
                    if result.component is not None:
                        comp = result.component
                        session.mount_component(comp["id"], comp["type"], comp.get("props", {}))
                        component_ids_for_message.append(comp["id"])
                        yield emit.build_tool_call_start(
                            component_id=comp["id"],
                            type_=comp["type"],
                            props=comp.get("props", {}),
                        )
                        yield emit.build_tool_call_end(component_id=comp["id"])

                elif isinstance(ev, MessageEnd):
                    stop_reason = ev.stop_reason

                elif isinstance(ev, LLMErrorEvent):
                    raise LLMUpstreamError(ev.detail or ev.message)

            # Persist the assistant message produced this turn.
            if assistant_buffer or component_ids_for_message:
                self._append_assistant_message(
                    session,
                    text="".join(assistant_buffer),
                    component_ids=component_ids_for_message,
                )
                assistant_buffer = []
                component_ids_for_message = []

            if stop_reason == "tool_use" and pending_tool_results:
                # Send tool_results back to the model and keep streaming.
                stream = self._llm.continue_with_tool_results(
                    session=session,
                    tool_results=pending_tool_results,
                    tools=tool_schemas,
                    system_prompt=self._system_prompt,
                    context=context,
                )
                pending_tool_results = []
                stop_reason = None
                continue

            # No more tool_use → turn is complete.
            break

    async def _build_context(self, session: ComposeSession, workspace_id: UUID | None) -> str:
        """Render this turn's context; account lookup failures degrade, never fail."""
        posting: PostingContextSummary | None = None
        if self._post_scheduler is not None and workspace_id is not None:
            try:
                posting = await self._post_scheduler.get_posting_context(workspace_id)
            except Exception as exc:  # noqa: BLE001 — context is best-effort
                logger.warning(
                    "compose.turn.posting_context_failed",
                    session_id=session.id,
                    workspace_id=str(workspace_id),
                    user_id=str(session.user_id),
                    error=str(exc),
                )
        return build_turn_context(self._clock(), posting, session)

    async def _remember_scheduled_post(
        self, session: ComposeSession, record: ScheduledPostRecord
    ) -> None:
        """Record a scheduled post and save the session right away.

        The turn-end save is skipped if the client disconnects, and a later
        turn must still know this post exists so it isn't scheduled twice.
        """
        session.record_scheduled_post(record)
        try:
            await self._repo.save(session)
        except Exception as exc:  # noqa: BLE001 — the post itself is already saved
            logger.warning(
                "compose.turn.scheduled_post_save_failed",
                session_id=session.id,
                workspace_id=str(session.workspace_id),
                user_id=str(session.user_id),
                post_id=record.post_id,
                error=str(exc),
            )

    async def _invoke_tool(self, ev: ToolUseEnd, ctx: ToolContext) -> ToolResult:
        """Look up and run a tool by name. Raises if the tool is unknown."""
        tool = self._tools.get(ev.tool_name)
        if tool is None:
            raise UnknownToolError(f"LLM requested unknown tool: {ev.tool_name}")
        try:
            result = await tool.execute(ev.arguments, ctx)
        except Exception as exc:  # noqa: BLE001 — bounded to tool boundary
            logger.exception(
                "compose.tool.execution_failed",
                tool=ev.tool_name,
                tool_use_id=ev.tool_use_id,
                error=str(exc),
            )
            raise ToolInvocationError(f"Tool '{ev.tool_name}' failed: {exc}") from exc
        # The tool implementation doesn't know which tool_use_id triggered
        # it — wire it in here so `continue_with_tool_results` can build a
        # valid tool_result block.
        result.tool_use_id = ev.tool_use_id
        result.tool_name = ev.tool_name
        return result

    async def _load_or_create(self, input_dto: RunComposeTurnInput) -> ComposeSession:
        """Fetch the session from Redis or create a fresh one."""
        if input_dto.session_id:
            existing = await self._repo.get(input_dto.session_id)
            if existing is not None and (
                existing.user_id != input_dto.user_id
                or existing.workspace_id != input_dto.workspace_id
            ):
                # Someone else's session: indistinguishable from a missing one.
                existing = None
            if existing is None:
                # Session id was supplied but missing/expired — surface a
                # domain error rather than silently starting over.
                raise SessionNotFoundError(
                    f"Compose session '{input_dto.session_id}' not found "
                    "(expired or never existed)."
                )
            return existing

        return ComposeSession(
            id=str(uuid4()),
            user_id=input_dto.user_id,
            workspace_id=input_dto.workspace_id,
        )

    def _append_user_message(self, session: ComposeSession, text: str) -> None:
        session.append_message(
            ChatMessage(
                id=str(uuid4()),
                role="user",
                content=text,
                created_at=datetime.now(UTC),
            )
        )

    def _append_assistant_message(
        self, session: ComposeSession, *, text: str, component_ids: list[str]
    ) -> None:
        session.append_message(
            ChatMessage(
                id=str(uuid4()),
                role="assistant",
                content=text,
                created_at=datetime.now(UTC),
                component_ids=list(component_ids),
            )
        )

    def _build_tool_schemas(self) -> list[dict[str, Any]]:
        """Render the registered tools as Anthropic tool-use schemas."""
        return [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.input_schema,
            }
            for t in self._tools.values()
        ]
