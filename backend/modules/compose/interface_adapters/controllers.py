"""Controllers — Layer 3.

Translate HTTP request payloads into use-case input DTOs and invoke the
use cases. Routers (Layer 4) call these and pass the result to a Presenter.

The ``StreamComposeTurnController`` is the only one that yields an async
iterator of AG-UI event dicts — `router.py` wraps that iterator in an
``EventSourceResponse``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from ..use_cases.handle_component_event import (
    HandleComponentEventInput,
    HandleComponentEventOutput,
    HandleComponentEventUseCase,
)
from ..use_cases.run_compose_turn import RunComposeTurnInput, RunComposeTurnUseCase


class StreamComposeTurnController:
    """Bridge HTTP ``POST /compose/stream`` to :class:`RunComposeTurnUseCase`."""

    def __init__(self, use_case: RunComposeTurnUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self,
        *,
        user_id: UUID,
        workspace_id: UUID | None,
        session_id: str | None,
        message: str,
        session_state: dict[str, Any] | None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Run the compose turn and yield AG-UI event dicts to the router."""
        async for event in self._use_case.execute(
            RunComposeTurnInput(
                user_id=user_id,
                workspace_id=workspace_id,
                session_id=session_id,
                message=message,
                session_state=session_state,
            )
        ):
            yield event


class HandleComponentEventController:
    """Bridge HTTP ``POST /compose/event`` to :class:`HandleComponentEventUseCase`."""

    def __init__(self, use_case: HandleComponentEventUseCase) -> None:
        """Wire the controller with its use case."""
        self._use_case = use_case

    async def handle(
        self,
        *,
        user_id: UUID,
        workspace_id: UUID | None,
        session_id: str,
        component_id: str,
        event: str,
        payload: dict[str, Any],
    ) -> HandleComponentEventOutput:
        """Run the use case and return its output DTO."""
        return await self._use_case.execute(
            HandleComponentEventInput(
                user_id=user_id,
                workspace_id=workspace_id,
                session_id=session_id,
                component_id=component_id,
                event=event,
                payload=payload,
            )
        )
