"""FastAPI router for the compose module — Layer 4.

Thin glue. The streaming endpoint accepts either a Bearer header or a
``?token=`` query parameter so it works in environments where SSE headers
cannot be set (e.g. ``EventSource`` in the browser).
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated, Any
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from core.exceptions import AuthenticationError
from core.security import decode_token
from core.telemetry import get_logger
from shared.deps import get_current_user
from shared.dto import CurrentUser
from shared.schemas import envelope

from ..interface_adapters.controllers import (
    HandleComponentEventController,
    StreamComposeTurnController,
)
from ..interface_adapters.presenters import ComposePresenter
from ..use_cases.handle_component_event import HandleComponentEventUseCase
from ..use_cases.ports import ComposeSessionRepositoryPort
from ..use_cases.run_compose_turn import RunComposeTurnUseCase
from .dependencies import (
    get_compose_session_repository,
    get_handle_component_event_use_case,
    get_run_compose_turn_use_case,
)

logger = get_logger(__name__)

router = APIRouter(prefix="/compose", tags=["compose"])


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class StreamComposeRequest(BaseModel):
    """Body for ``POST /compose/stream``."""

    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=128)
    session_state: dict[str, Any] | None = Field(default=None)


class ComponentEventRequest(BaseModel):
    """Body for ``POST /compose/event``."""

    session_id: str = Field(min_length=1, max_length=128)
    component_id: str = Field(min_length=1, max_length=128)
    event: str = Field(min_length=1, max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Auth — bearer header OR ?token= query param
# ---------------------------------------------------------------------------


async def get_stream_user(
    authorization: Annotated[str | None, Header()] = None,
    token: Annotated[str | None, Query()] = None,
) -> CurrentUser:
    """Resolve the calling user from a Bearer header or a `?token=` param.

    SSE clients (browser ``EventSource``) cannot set custom headers, so
    we fall back to a query token. The token is still a fully-signed JWT
    so the security posture is identical to the header-based path.
    """
    raw_token: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization.split(None, 1)[1].strip()
    if raw_token is None and token:
        raw_token = token
    if not raw_token:
        raise AuthenticationError("Missing bearer token or ?token= query param")

    try:
        claims = decode_token(raw_token)
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Access token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid access token") from exc

    if claims.get("type") != "access":
        raise AuthenticationError("Wrong token type — access token required")

    try:
        user_id = UUID(claims["sub"])
    except (KeyError, ValueError) as exc:
        raise AuthenticationError("Malformed token subject") from exc

    workspace_id_raw = claims.get("workspace_id")
    try:
        workspace_id = UUID(workspace_id_raw) if workspace_id_raw else None
    except ValueError as exc:
        raise AuthenticationError("Invalid workspace id in token") from exc

    return CurrentUser(
        user_id=user_id,
        email=claims.get("email", ""),
        workspace_id=workspace_id,
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/stream")
async def stream_compose_turn(
    body: StreamComposeRequest,
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_stream_user)],
    use_case: Annotated[RunComposeTurnUseCase, Depends(get_run_compose_turn_use_case)],
) -> EventSourceResponse:
    """Stream a compose turn as Server-Sent Events.

    Each emitted event is a `data: <json>` line whose payload conforms to
    the frontend ``AgUiEvent`` union in ``frontend/src/types/a2ui.ts``.
    """
    controller = StreamComposeTurnController(use_case)

    async def event_iterator() -> AsyncIterator[dict[str, Any]]:
        """Forward AG-UI dicts as SSE ``data:`` lines.

        Aborts cleanly if the client disconnects mid-stream.
        """
        try:
            async for ev in controller.handle(
                user_id=current_user.user_id,
                workspace_id=current_user.workspace_id,
                session_id=body.session_id,
                message=body.message,
                session_state=body.session_state,
            ):
                if await request.is_disconnected():
                    logger.info(
                        "compose.stream.client_disconnected",
                        session_id=body.session_id,
                    )
                    break
                yield {"data": json.dumps(ev, separators=(",", ":"))}
        except Exception as exc:  # noqa: BLE001 — bound to SSE error envelope
            logger.exception("compose.stream.unhandled", error=str(exc))
            yield {
                "data": json.dumps(
                    {
                        "type": "RUN_ERROR",
                        "message": "Internal error during compose turn",
                    },
                    separators=(",", ":"),
                )
            }

    return EventSourceResponse(event_iterator())


@router.post("/event", status_code=status.HTTP_202_ACCEPTED)
async def post_component_event(
    body: ComponentEventRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case: Annotated[HandleComponentEventUseCase, Depends(get_handle_component_event_use_case)],
) -> dict[str, Any]:
    """Apply a frontend component event to the persisted session state."""
    controller = HandleComponentEventController(use_case)
    output = await controller.handle(
        user_id=current_user.user_id,
        workspace_id=current_user.workspace_id,
        session_id=body.session_id,
        component_id=body.component_id,
        event=body.event,
        payload=body.payload,
    )
    return envelope(ComposePresenter.component_event(output).model_dump())


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_compose_session(
    session_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    repo: Annotated[ComposeSessionRepositoryPort, Depends(get_compose_session_repository)],
) -> Response:
    """Hard-delete a compose session immediately (used on "Start over")."""
    existing = await repo.get(session_id)
    if (
        existing is not None
        and existing.user_id == current_user.user_id
        and existing.workspace_id == current_user.workspace_id
    ):
        await repo.delete(session_id)
    # Always 204 (idempotent + no enumeration via 404).
    return Response(status_code=status.HTTP_204_NO_CONTENT)
