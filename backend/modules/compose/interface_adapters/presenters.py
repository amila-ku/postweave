"""Presenters — Layer 3.

Translate use-case output DTOs into HTTP response schemas (Pydantic models).
The streaming endpoint does not use a presenter — it emits AG-UI dicts
directly via :class:`agui_emitter`.
"""

from __future__ import annotations

from pydantic import BaseModel

from ..use_cases.handle_component_event import HandleComponentEventOutput


class ComponentEventAck(BaseModel):
    """HTTP response body for ``POST /compose/event``."""

    session_id: str
    accepted: bool
    follow_up_message: str | None = None


class ComposePresenter:
    """Static helpers mapping output DTOs to response models."""

    @staticmethod
    def component_event(output: HandleComponentEventOutput) -> ComponentEventAck:
        """Translate :class:`HandleComponentEventOutput` to ``ComponentEventAck``."""
        return ComponentEventAck(
            session_id=output.session_id,
            accepted=output.accepted,
            follow_up_message=output.follow_up_message,
        )
