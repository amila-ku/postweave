"""Apply a frontend `component_event` to the persisted session state.

When the user interacts with an AG-UI card (e.g. selects platforms in
the `PlatformPicker`), the frontend POSTs a `component_event` to the
backend (CLAUDE.md §16.2). This use case records the new component
state in Redis so subsequent turns can reference it, and signals
whether the caller should kick off a new compose turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from core.telemetry import get_logger

from ..entities.exceptions import SessionNotFoundError
from .ports import ComposeSessionRepositoryPort

logger = get_logger(__name__)


@dataclass
class HandleComponentEventInput:
    """Input DTO — mirrors the frontend `ComponentEventPayload` (a2ui.ts)."""

    user_id: UUID
    workspace_id: UUID | None
    session_id: str
    component_id: str
    event: str
    payload: dict[str, Any]


@dataclass
class HandleComponentEventOutput:
    """Tells the caller what to do next."""

    session_id: str
    accepted: bool
    follow_up_message: str | None


# Events that should trigger a new compose turn so the agent can react.
_FOLLOWUP_TRIGGERS: dict[str, str] = {
    "platform_selected": "Got it — those are the platforms I'll target.",
    "draft_changed": "Thanks for the edit — I have the latest draft.",
    "time_slot_selected": "Great, that time slot is locked in.",
    "media_attached": "Got the media attachment.",
    "schedule_requested": "Scheduling now…",
}


class HandleComponentEventUseCase:
    """Apply a frontend component event to the session and persist it."""

    def __init__(self, repo: ComposeSessionRepositoryPort) -> None:
        self._repo = repo

    async def execute(self, input_dto: HandleComponentEventInput) -> HandleComponentEventOutput:
        """Update component props, persist, return whether the agent should re-run."""
        session = await self._repo.get(input_dto.session_id)
        if session is None:
            raise SessionNotFoundError(f"Compose session '{input_dto.session_id}' not found.")

        if session.user_id != input_dto.user_id or session.workspace_id != input_dto.workspace_id:
            # Someone else's session, or this user's session in another
            # workspace: indistinguishable from a missing one.
            raise SessionNotFoundError(f"Compose session '{input_dto.session_id}' not found.")

        current = session.mounted_components.get(input_dto.component_id)
        if current is None:
            logger.warning(
                "compose.event.unknown_component",
                session_id=input_dto.session_id,
                component_id=input_dto.component_id,
                event=input_dto.event,
            )
            await self._repo.save(session)
            return HandleComponentEventOutput(
                session_id=session.id, accepted=False, follow_up_message=None
            )

        # Merge the payload into the component's props — payload is the
        # authoritative shape the frontend emits (validated client-side).
        merged_props: dict[str, Any] = {**current.get("props", {}), **input_dto.payload}
        session.update_component_props(input_dto.component_id, merged_props)
        await self._repo.save(session)

        follow_up = _FOLLOWUP_TRIGGERS.get(input_dto.event)
        return HandleComponentEventOutput(
            session_id=session.id,
            accepted=True,
            follow_up_message=follow_up,
        )
