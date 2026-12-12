"""Presenters + response schemas for the channels API — Layer 3.

Pydantic models live here (not in entities) — they are HTTP-shaped DTOs,
not domain objects.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ..entities.channel import Channel, Platform
from ..use_cases.complete_oauth import CompleteOAuthOutput
from ..use_cases.disconnect_channel import DisconnectChannelOutput
from ..use_cases.init_oauth import InitOAuthOutput
from ..use_cases.list_channels import ListChannelsOutput
from ..use_cases.refresh_channel_token import RefreshChannelTokenOutput
from ..use_cases.sync_provider_channels import (
    SyncProviderChannelsOutput,
)

# ---- Response schemas -------------------------------------------------------


class ChannelResponse(BaseModel):
    """Channel as exposed to the frontend (tokens never serialised)."""

    id: UUID
    workspace_id: UUID
    platform: Platform
    external_account_id: str
    display_name: str | None
    avatar_url: str | None
    scopes: list[str]
    status: str
    provider: str = "direct"
    token_expires_at: datetime | None
    tiktok_account_type: str | None
    twitter_tier: str | None
    needs_reconnect_at: datetime | None
    last_refresh_error: str | None
    created_at: datetime | None
    updated_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class InitOAuthResponse(BaseModel):
    """Response body for ``POST /channels/{platform}/connect``."""

    authorize_url: str
    state: str
    expires_at: datetime


class OAuthCallbackResponse(BaseModel):
    """Response body for ``GET /channels/{platform}/callback``."""

    status: str = Field(description="``ok`` on success, ``error`` on failure.")
    channel_id: UUID | None = None
    platform: Platform | None = None
    display_name: str | None = None
    external_account_id: str | None = None
    redirect_to: str | None = None
    error: str | None = None


class SyncChannelsResponse(BaseModel):
    """Response body for ``POST /channels/{platform}/sync`` (ADR-016)."""

    workspace_id: UUID
    platform: Platform
    synced: int
    channels: list[ChannelResponse]


class DisconnectChannelResponse(BaseModel):
    """Response body for ``DELETE /channels/{id}``."""

    channel_id: UUID
    revoked: bool


class RefreshChannelTokenResponse(BaseModel):
    """Response body for ``POST /channels/{id}/refresh``."""

    channel_id: UUID
    refreshed: bool
    needs_reconnect: bool
    error: str | None = None
    expires_at: datetime | None = None


# ---- Presenters -------------------------------------------------------------


class ChannelPresenter:
    """Channel domain entity → :class:`ChannelResponse`."""

    @staticmethod
    def one(channel: Channel) -> ChannelResponse:
        """Project one entity (never includes tokens)."""
        return ChannelResponse(
            id=channel.id,
            workspace_id=channel.workspace_id,
            platform=channel.platform,
            external_account_id=channel.external_account_id,
            display_name=channel.display_name,
            avatar_url=channel.avatar_url,
            scopes=list(channel.scopes),
            status=channel.status.value,
            provider=channel.provider,
            token_expires_at=channel.token_expires_at,
            tiktok_account_type=channel.tiktok_account_type,
            twitter_tier=channel.twitter_tier,
            needs_reconnect_at=channel.needs_reconnect_at,
            last_refresh_error=channel.last_refresh_error,
            created_at=channel.created_at,
            updated_at=channel.updated_at,
        )

    @classmethod
    def many(cls, output: ListChannelsOutput) -> list[ChannelResponse]:
        """Project the list use case output."""
        return [cls.one(c) for c in output.channels]


class InitOAuthPresenter:
    """``InitOAuthOutput`` → :class:`InitOAuthResponse`."""

    @staticmethod
    def response(output: InitOAuthOutput) -> InitOAuthResponse:
        """Project the use case output."""
        return InitOAuthResponse(
            authorize_url=output.authorize_url,
            state=output.state,
            expires_at=output.expires_at,
        )


class CompleteOAuthPresenter:
    """``CompleteOAuthOutput`` → :class:`OAuthCallbackResponse`."""

    @staticmethod
    def success(
        output: CompleteOAuthOutput, *, redirect_to: str | None = None
    ) -> OAuthCallbackResponse:
        """Build a success response."""
        return OAuthCallbackResponse(
            status="ok",
            channel_id=output.channel_id,
            platform=output.platform,
            display_name=output.display_name,
            external_account_id=output.external_account_id,
            redirect_to=redirect_to,
        )

    @staticmethod
    def failure(
        platform: Platform, error: str, *, redirect_to: str | None = None
    ) -> OAuthCallbackResponse:
        """Build a failure response (used when the provider returns ``error=...``)."""
        return OAuthCallbackResponse(
            status="error",
            platform=platform,
            error=error,
            redirect_to=redirect_to,
        )


class SyncChannelsPresenter:
    """Sync output → :class:`SyncChannelsResponse`."""

    @staticmethod
    def response(output: SyncProviderChannelsOutput) -> SyncChannelsResponse:
        """Project a sync output."""
        return SyncChannelsResponse(
            workspace_id=output.workspace_id,
            platform=output.platform,
            synced=len(output.channels),
            channels=[ChannelPresenter.one(c) for c in output.channels],
        )


class DisconnectChannelPresenter:
    """``DisconnectChannelOutput`` → :class:`DisconnectChannelResponse`."""

    @staticmethod
    def response(output: DisconnectChannelOutput) -> DisconnectChannelResponse:
        """Project the use case output."""
        return DisconnectChannelResponse(
            channel_id=output.channel_id,
            revoked=output.revoked,
        )


class RefreshChannelTokenPresenter:
    """``RefreshChannelTokenOutput`` → :class:`RefreshChannelTokenResponse`."""

    @staticmethod
    def response(output: RefreshChannelTokenOutput) -> RefreshChannelTokenResponse:
        """Project the use case output."""
        return RefreshChannelTokenResponse(
            channel_id=output.channel_id,
            refreshed=output.refreshed,
            needs_reconnect=output.needs_reconnect,
            error=output.error,
            expires_at=output.expires_at,
        )
