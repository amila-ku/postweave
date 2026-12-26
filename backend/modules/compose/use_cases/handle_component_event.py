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
                # Not `event=`: structlog's first parameter is named `event`.
                component_event=input_dto.event,
            )
            await self._repo.save(session)
            return HandleComponentEventOutput(
                session_id=session.id, accepted=False, follow_up_message=None
            )

        merged_props = _apply_event(
            current.get("type"), current.get("props", {}), input_dto.event, input_dto.payload
        )
        session.update_component_props(input_dto.component_id, merged_props)
        await self._repo.save(session)

        follow_up = _FOLLOWUP_TRIGGERS.get(input_dto.event)
        return HandleComponentEventOutput(
            session_id=session.id,
            accepted=True,
            follow_up_message=follow_up,
        )


def _apply_event(
    component_type: str | None,
    props: dict[str, Any],
    event: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Return the component's props after ``event``.

    Most events carry the component's new state, so the payload is merged
    in. ``MediaPicker`` events are not state snapshots: ``media_uploaded``
    carries one asset and ``media_selected`` the full selection. They are
    folded into ``selected_ids`` (the card's own prop), the single list the
    agent reads as "media the user picked".
    """
    if component_type != "MediaPicker" or event not in ("media_selected", "media_uploaded"):
        return {**props, **payload}

    updated = dict(props)
    selected = [s for s in props.get("selected_ids") or [] if isinstance(s, str)]
    if event == "media_selected":
        ids = payload.get("ids")
        selected = [i for i in ids if isinstance(i, str)] if isinstance(ids, list) else selected
    else:
        asset_id = payload.get("id")
        if isinstance(asset_id, str):
            if asset_id not in selected:
                selected.append(asset_id)
            assets = [
                a
                for a in props.get("assets") or []
                if isinstance(a, dict) and a.get("id") != asset_id
            ]
            updated["assets"] = [payload, *assets]
    updated["selected_ids"] = list(dict.fromkeys(selected))
    return updated
