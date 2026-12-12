"""FastAPI router for the channels module — Layer 4.

Endpoints (all mounted under ``/api/v1`` by ``main.create_app``):

* ``GET    /channels``                       — list connected channels (auth)
* ``POST   /channels/{platform}/connect``    — start OAuth, returns authorize URL (auth)
* ``GET    /channels/{platform}/callback``   — provider redirect target (public, validates state)
* ``DELETE /channels/{id}``                  — soft-disconnect (auth)
* ``POST   /channels/{id}/refresh``          — force token refresh, debug only (auth)
* ``POST   /channels/{platform}/sync``       — upsert provider-held accounts, ADR-016 (auth)
* ``POST   /channels/postforme/webhook``     — Post for Me webhook (public, shared secret)
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Annotated, cast
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from core.config import settings
from core.exceptions import AuthenticationError
from core.telemetry import get_logger
from shared.deps import get_current_user
from shared.dto import CurrentUser
from shared.schemas import Envelope, envelope

from ..entities.channel import SUPPORTED_PLATFORMS, Platform
from ..entities.exceptions import (
    ChannelNotFoundError,
    UnsupportedPlatformError,
)
from ..interface_adapters.controllers import (
    CompleteOAuthController,
    DisconnectChannelController,
    InitOAuthController,
    ListChannelsController,
    RefreshChannelTokenController,
    SyncProviderChannelsController,
)
from ..interface_adapters.presenters import (
    ChannelPresenter,
    ChannelResponse,
    CompleteOAuthPresenter,
    DisconnectChannelPresenter,
    DisconnectChannelResponse,
    InitOAuthPresenter,
    InitOAuthResponse,
    OAuthCallbackResponse,
    RefreshChannelTokenPresenter,
    RefreshChannelTokenResponse,
    SyncChannelsPresenter,
    SyncChannelsResponse,
)
from ..use_cases.reconcile_provider_event import (
    AccountLostEvent,
    ReconcileProviderEventUseCase,
)
from ..use_cases.sync_provider_channels import SyncProviderChannelsUseCase
from .dependencies import (
    get_channel_repository,
    get_complete_oauth_use_case_factory,
    get_disconnect_channel_use_case_factory,
    get_init_oauth_use_case_factory,
    get_list_channels_use_case,
    get_reconcile_provider_event_use_case,
    get_refresh_channel_token_use_case_factory,
    get_sync_provider_channels_use_case_factory,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/channels", tags=["channels"])


# ---- Helpers ---------------------------------------------------------------


def _parse_platform(platform: str) -> Platform:
    """Validate the path parameter against :data:`SUPPORTED_PLATFORMS`."""
    if platform not in SUPPORTED_PLATFORMS:
        raise UnsupportedPlatformError(f"Unsupported platform: {platform}")
    return cast(Platform, platform)


def _frontend_redirect(platform: Platform, *, ok: bool, error: str | None = None) -> str:
    """Build the post-OAuth redirect URL into the frontend's channels page."""
    base = settings.cors_origins_list[0] if settings.cors_origins_list else ""
    qs = f"?platform={platform}&status={'ok' if ok else 'error'}"
    if error:
        # `error` is platform-supplied text, treat as opaque; the frontend
        # presents it after sanitisation.
        qs += f"&error={quote(error)[:200]}"
    return f"{base}/channels{qs}"


def _require_workspace(user: CurrentUser) -> UUID:
    """Return the active workspace id from the bearer/header, else 401."""
    if user.workspace_id is None:
        raise AuthenticationError("Active workspace not selected")
    return user.workspace_id


# ---- Endpoints -------------------------------------------------------------


@router.get(
    "",
    response_model=Envelope[list[ChannelResponse]],
    summary="List connected channels for the active workspace",
)
async def list_channels(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    use_case=Depends(get_list_channels_use_case),
) -> dict[str, object]:
    """Return all non-deleted channels for the active workspace."""
    workspace_id = _require_workspace(user)
    controller = ListChannelsController(use_case)
    output = await controller.handle(workspace_id=workspace_id)
    return envelope(ChannelPresenter.many(output))


@router.post(
    "/{platform}/connect",
    response_model=Envelope[InitOAuthResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Begin an OAuth flow for the given platform",
)
async def connect_channel(
    platform: str,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    init_factory=Depends(get_init_oauth_use_case_factory),
) -> dict[str, object]:
    """Generate state + PKCE (if applicable), persist, and return the authorize URL."""
    plat = _parse_platform(platform)
    workspace_id = _require_workspace(user)
    use_case = init_factory(plat)
    controller = InitOAuthController(use_case)
    output = await controller.handle(
        user_id=user.user_id,
        workspace_id=workspace_id,
        platform=plat,
    )
    logger.info(
        "channels.oauth.init",
        platform=plat,
        workspace_id=str(workspace_id),
        user_id=str(user.user_id),
    )
    return envelope(InitOAuthPresenter.response(output))


@router.get(
    "/{platform}/callback",
    response_model=Envelope[OAuthCallbackResponse],
    summary="OAuth provider redirect target — exchanges the code for tokens",
)
async def oauth_callback(
    platform: str,
    code: Annotated[str | None, Query(description="Authorization code from provider")] = None,
    state: Annotated[str | None, Query(description="CSRF state echoed by provider")] = None,
    error: Annotated[
        str | None,
        Query(description="Provider error code (when the user denied or timed out)"),
    ] = None,
    error_description: Annotated[str | None, Query(alias="error_description")] = None,
    complete_factory=Depends(get_complete_oauth_use_case_factory),
) -> dict[str, object]:
    """Handle the provider redirect; return a status payload + redirect target."""
    plat = _parse_platform(platform)

    # Provider returned an error — surface it without touching the DB.
    if error is not None:
        msg = error_description or error
        logger.warning("channels.oauth.callback.provider_error", platform=plat, error=msg)
        return envelope(
            CompleteOAuthPresenter.failure(
                plat,
                error=msg,
                redirect_to=_frontend_redirect(plat, ok=False, error=msg),
            )
        )

    if code is None or state is None:
        logger.warning("channels.oauth.callback.missing_params", platform=plat)
        return envelope(
            CompleteOAuthPresenter.failure(
                plat,
                error="Missing code or state",
                redirect_to=_frontend_redirect(plat, ok=False, error="missing_params"),
            )
        )

    use_case = complete_factory(plat)
    controller = CompleteOAuthController(use_case)
    output = await controller.handle(platform=plat, code=code, state=state)

    logger.info(
        "channels.oauth.callback.ok",
        platform=plat,
        channel_id=str(output.channel_id),
        workspace_id=str(output.workspace_id),
    )

    return envelope(
        CompleteOAuthPresenter.success(
            output,
            redirect_to=_frontend_redirect(plat, ok=True),
        )
    )


async def _verify_postforme_secret(request: Request) -> None:
    """Check ``Post-For-Me-Webhook-Secret`` before anything else runs (ADR-016).

    Declared as a dependency ahead of the use-case dependency so a bad or
    missing secret fails closed (401; 503 when unconfigured) before any
    repository is built.
    """
    from modules.channels.postforme.interface_adapters.postforme_webhook import (
        WEBHOOK_SECRET_HEADER,
        secret_matches,
    )

    configured = settings.postforme_webhook_secret.get_secret_value()
    if not configured:
        logger.error("postforme.webhook_secret_missing")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Post for Me webhook secret is not configured",
        )
    if not secret_matches(request.headers.get(WEBHOOK_SECRET_HEADER), configured):
        logger.warning("postforme.webhook_bad_secret")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Post for Me webhook secret",
        )


@router.post(
    "/postforme/webhook",
    include_in_schema=False,
    summary="Post for Me webhook receiver (shared-secret verified, ADR-016)",
)
async def postforme_webhook(
    request: Request,
    _verified: None = Depends(_verify_postforme_secret),
    reconciler: ReconcileProviderEventUseCase = Depends(get_reconcile_provider_event_use_case),
) -> dict[str, object]:
    """Reconcile a verified Post for Me event.

    Unknown or irrelevant events still return 200 so Post for Me does not
    retry them; only processing errors return 5xx (and get retried).
    """
    from modules.channels.postforme.interface_adapters.postforme_webhook import (
        translate_event,
    )

    try:
        payload = json.loads((await request.body()).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON body"
        ) from exc
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Webhook payload must be an object"
        )
    event_type = str(payload.get("event_type") or "")
    event = translate_event(payload)
    if event is None:
        output_handled, output_reason = False, "ignored event"
    elif isinstance(event, AccountLostEvent):
        result = await reconciler.apply_account_lost(event)
        output_handled, output_reason = result.handled, result.reason
    else:
        result = await reconciler.apply_post_result(event)
        output_handled, output_reason = result.handled, result.reason
    # Never log the payload itself: account events carry platform tokens.
    logger.info(
        "postforme.webhook_received",
        event_type=event_type,
        handled=output_handled,
        reason=output_reason,
    )
    return {"success": True, "handled": output_handled, "reason": output_reason}


@router.post(
    "/{platform}/sync",
    response_model=Envelope[SyncChannelsResponse],
    summary="Upsert provider-held accounts into channels (ADR-016)",
)
async def sync_provider_channels(
    platform: str,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    sync_factory: Callable[[Platform], SyncProviderChannelsUseCase] = Depends(
        get_sync_provider_channels_use_case_factory
    ),
) -> dict[str, object]:
    """List the provider's accounts tagged with the caller's workspace and upsert them.

    The workspace comes from the authenticated user, never from the
    provider redirect's query string.
    """
    plat = _parse_platform(platform)
    workspace_id = _require_workspace(user)
    controller = SyncProviderChannelsController(sync_factory(plat))
    output = await controller.handle(workspace_id=workspace_id, platform=plat)
    logger.info(
        "channels.provider.sync",
        platform=plat,
        workspace_id=str(workspace_id),
        synced=len(output.channels),
    )
    return envelope(SyncChannelsPresenter.response(output))


@router.delete(
    "/{channel_id}",
    response_model=Envelope[DisconnectChannelResponse],
    summary="Soft-disconnect a channel and best-effort revoke its token",
)
async def disconnect_channel(
    channel_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    channel_repo=Depends(get_channel_repository),
    disconnect_factory=Depends(get_disconnect_channel_use_case_factory),
) -> dict[str, object]:
    """Resolve the channel's platform, then run the disconnect use case."""
    workspace_id = _require_workspace(user)
    # We need the platform to pick the right gateway for revocation.
    channel = await channel_repo.get_by_id(channel_id)
    if channel is None:
        raise ChannelNotFoundError(f"Channel {channel_id} not found")

    use_case = disconnect_factory(channel.platform, channel.provider)
    controller = DisconnectChannelController(use_case)
    output = await controller.handle(channel_id=channel_id, workspace_id=workspace_id)
    logger.info(
        "channels.disconnect",
        platform=channel.platform,
        channel_id=str(channel_id),
        revoked=output.revoked,
    )
    return envelope(DisconnectChannelPresenter.response(output))


@router.post(
    "/{channel_id}/refresh",
    response_model=Envelope[RefreshChannelTokenResponse],
    summary="Force a token refresh (debug)",
)
async def refresh_channel(
    channel_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    channel_repo=Depends(get_channel_repository),
    refresh_factory=Depends(get_refresh_channel_token_use_case_factory),
) -> dict[str, object]:
    """Resolve the channel's platform, then run the refresh use case."""
    workspace_id = _require_workspace(user)
    channel = await channel_repo.get_by_id_including_deleted(channel_id)
    if channel is None:
        raise ChannelNotFoundError(f"Channel {channel_id} not found")
    if channel.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Channel does not belong to the active workspace",
        )

    use_case = refresh_factory(channel.platform, channel.provider)
    controller = RefreshChannelTokenController(use_case)
    output = await controller.handle(channel_id=channel_id)
    logger.info(
        "channels.token.refresh",
        platform=channel.platform,
        channel_id=str(channel_id),
        refreshed=output.refreshed,
        needs_reconnect=output.needs_reconnect,
    )
    return envelope(RefreshChannelTokenPresenter.response(output))
