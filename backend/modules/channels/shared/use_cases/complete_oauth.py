"""CompleteOAuthUseCase — Layer 2.

Handles the OAuth provider callback: validates the CSRF ``state``, exchanges
the authorization code for tokens via the platform's :class:`ChannelOAuthPort`,
upserts a :class:`Channel`, and marks the state row consumed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from shared.ids import new_id

from ..entities.channel import Channel, ChannelStatus, Platform
from ..entities.exceptions import OAuthCallbackError, OAuthStateInvalidError
from .ports import ChannelOAuthPort, ChannelRepository, OAuthStateRepository


@dataclass
class CompleteOAuthInput:
    """Input DTO for :class:`CompleteOAuthUseCase`."""

    platform: Platform
    code: str
    state: str


@dataclass
class CompleteOAuthOutput:
    """Output DTO returned by :class:`CompleteOAuthUseCase`."""

    channel_id: UUID
    workspace_id: UUID
    platform: Platform
    display_name: str | None
    external_account_id: str


class CompleteOAuthUseCase:
    """Validate state, exchange code, upsert channel."""

    def __init__(
        self,
        state_repo: OAuthStateRepository,
        channel_repo: ChannelRepository,
        oauth_port: ChannelOAuthPort,
    ) -> None:
        """Wire the use case with its repositories + gateway port."""
        self._state_repo = state_repo
        self._channel_repo = channel_repo
        self._oauth_port = oauth_port

    async def execute(self, input_dto: CompleteOAuthInput) -> CompleteOAuthOutput:
        """Execute the callback.

        Raises:
            OAuthStateInvalidError: state is unknown / expired / consumed
                / belongs to a different platform.
            OAuthCallbackError: provider rejected the code exchange.
        """
        state_row = await self._state_repo.get_by_state(input_dto.state)
        if state_row is None:
            raise OAuthStateInvalidError("Unknown OAuth state")
        if state_row.consumed:
            raise OAuthStateInvalidError("OAuth state already consumed")
        if state_row.is_expired():
            raise OAuthStateInvalidError("OAuth state expired")
        if state_row.platform != input_dto.platform:
            raise OAuthStateInvalidError(
                f"OAuth state platform mismatch — state for "
                f"{state_row.platform}, callback for {input_dto.platform}"
            )

        try:
            tokens = await self._oauth_port.exchange_code(
                code=input_dto.code,
                code_verifier=state_row.code_verifier,
            )
        except OAuthCallbackError:
            raise
        except Exception as exc:  # noqa: BLE001 — translate to domain error
            raise OAuthCallbackError(f"Token exchange failed: {exc}") from exc

        if not tokens.external_account_id:
            raise OAuthCallbackError("Provider did not return an account identifier")

        # Upsert: if we already have a (workspace, platform, external_account)
        # row (possibly soft-deleted), revive and overwrite it; else insert.
        existing = await self._channel_repo.find_by_workspace_platform_external(
            workspace_id=state_row.workspace_id,
            platform=input_dto.platform,
            external_account_id=tokens.external_account_id,
        )
        now = datetime.now(UTC)
        if existing is None:
            channel = Channel(
                id=new_id(),
                workspace_id=state_row.workspace_id,
                platform=input_dto.platform,
                external_account_id=tokens.external_account_id,
                display_name=tokens.display_name,
                avatar_url=tokens.avatar_url,
                access_token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                token_expires_at=tokens.expires_at,
                scopes=list(tokens.scopes),
                status=ChannelStatus.ACTIVE,
                created_at=now,
                updated_at=now,
            )
        else:
            channel = existing
            channel.display_name = tokens.display_name or channel.display_name
            channel.avatar_url = tokens.avatar_url or channel.avatar_url
            channel.access_token = tokens.access_token
            channel.refresh_token = tokens.refresh_token
            channel.token_expires_at = tokens.expires_at
            channel.scopes = list(tokens.scopes)
            channel.status = ChannelStatus.ACTIVE
            # ADR-016: a direct OAuth completion takes the row over from any
            # unified provider it was connected through before.
            channel.provider = "direct"
            channel.provider_account_id = None
            channel.deleted_at = None
            channel.deletion_scheduled_at = None
            channel.last_refresh_error = None
            channel.needs_reconnect_at = None
            channel.updated_at = now

        await self._channel_repo.save(channel)
        await self._state_repo.mark_consumed(state_row.id)

        return CompleteOAuthOutput(
            channel_id=channel.id,
            workspace_id=channel.workspace_id,
            platform=channel.platform,
            display_name=channel.display_name,
            external_account_id=channel.external_account_id,
        )
