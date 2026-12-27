"""Sync provider-managed channels — Layer 2 (ADR-016).

Provider-held accounts (Post for Me) have no authorization code for us to
exchange: after the provider-hosted authorize flow the account exists at the
provider, tagged with our workspace (Post for Me ``external_id``). This use
case lists those accounts and upserts one :class:`Channel` row per account.

The workspace always comes from the authenticated caller — never from
browser-supplied input such as the ``accountIds`` query parameter on the
provider's redirect — and which provider serves a platform is decided by the
DI layer (routing setting), not here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from shared.ids import new_id

from ..entities.channel import (
    PROVIDER_MANAGED,
    Channel,
    ChannelProvider,
    ChannelStatus,
    Platform,
)
from .ports import ChannelRepository, ProviderAccount, ProviderAccountsPort


async def upsert_provider_account(
    channel_repo: ChannelRepository,
    *,
    workspace_id: UUID,
    platform: Platform,
    account: ProviderAccount,
    provider: ChannelProvider,
    now: datetime,
) -> Channel:
    """Insert/revive one channel row for a provider account and persist it.

    The encrypted ``access_token`` column holds the provider account id as a
    sentinel (the column is NOT NULL); refresh token and expiry stay ``None``
    so the 4-hourly refresh pass skips provider-managed channels.
    """
    external_account_id = account.network_unique_id or account.id
    display_name = account.nickname or account.username
    existing = await channel_repo.find_by_workspace_platform_external(
        workspace_id=workspace_id,
        platform=platform,
        external_account_id=external_account_id,
    )
    if existing is None:
        channel = Channel(
            id=new_id(),
            workspace_id=workspace_id,
            platform=platform,
            external_account_id=external_account_id,
            display_name=display_name,
            avatar_url=account.profile_picture_url,
            access_token=account.id,
            refresh_token=None,
            token_expires_at=None,
            scopes=[],
            status=ChannelStatus.ACTIVE,
            provider=provider,
            provider_account_id=account.id,
            created_at=now,
            updated_at=now,
        )
    else:
        # Reconnect / provider switch: the row takes the new provider's
        # identity, so publishing follows the account's current provider.
        channel = existing
        channel.external_account_id = external_account_id
        channel.display_name = display_name or channel.display_name
        channel.avatar_url = account.profile_picture_url or channel.avatar_url
        channel.access_token = account.id
        channel.refresh_token = None
        channel.token_expires_at = None
        channel.scopes = []
        channel.status = ChannelStatus.ACTIVE
        channel.provider = provider
        channel.provider_account_id = account.id
        channel.deleted_at = None
        channel.deletion_scheduled_at = None
        channel.last_refresh_error = None
        channel.needs_reconnect_at = None
        channel.updated_at = now
    await channel_repo.save(channel)
    return channel


@dataclass
class SyncProviderChannelsInput:
    """Input DTO for :class:`SyncProviderChannelsUseCase`."""

    workspace_id: UUID
    platform: Platform


@dataclass
class SyncProviderChannelsOutput:
    """Output DTO — channels synced (connected accounts upserted)."""

    workspace_id: UUID
    platform: Platform
    channels: list[Channel]


class SyncProviderChannelsUseCase:
    """List the provider's accounts for the workspace and upsert Channel rows."""

    def __init__(
        self,
        channel_repo: ChannelRepository,
        provider_port: ProviderAccountsPort,
        *,
        provider: ChannelProvider,
    ) -> None:
        """Wire the use case with its repository, provider port and provider name.

        Raises:
            ValueError: If ``provider`` is a direct (non provider-managed) one.
        """
        if provider not in PROVIDER_MANAGED:
            raise ValueError(f"Provider sync needs a provider-managed provider, got {provider!r}")
        self._channel_repo = channel_repo
        self._provider_port = provider_port
        self._provider = provider

    async def execute(self, input_dto: SyncProviderChannelsInput) -> SyncProviderChannelsOutput:
        """Sync every provider account for (workspace, platform)."""
        accounts = await self._provider_port.list_accounts(
            tenant_id=str(input_dto.workspace_id),
            network=input_dto.platform,
        )
        now = datetime.now(UTC)
        channels: list[Channel] = []
        for account in accounts:
            if not account.is_active:
                await self._mark_disconnected_if_present(input_dto, account, now)
                continue
            channels.append(
                await upsert_provider_account(
                    self._channel_repo,
                    workspace_id=input_dto.workspace_id,
                    platform=input_dto.platform,
                    account=account,
                    provider=self._provider,
                    now=now,
                )
            )
        return SyncProviderChannelsOutput(
            workspace_id=input_dto.workspace_id,
            platform=input_dto.platform,
            channels=channels,
        )

    async def _mark_disconnected_if_present(
        self,
        input_dto: SyncProviderChannelsInput,
        account: ProviderAccount,
        now: datetime,
    ) -> None:
        """Flip a locally-known channel to NEEDS_RECONNECT when the provider lost it.

        Only rows still linked to this provider account are touched — a row
        that has since moved to another provider is left alone.
        """
        existing = await self._channel_repo.find_by_workspace_platform_external(
            workspace_id=input_dto.workspace_id,
            platform=input_dto.platform,
            external_account_id=account.network_unique_id or account.id,
        )
        if (
            existing is not None
            and existing.provider_account_id == account.id
            and existing.status == ChannelStatus.ACTIVE
        ):
            existing.mark_needs_reconnect(
                "The provider reports this account as disconnected — reconnect the channel"
            )
            existing.updated_at = now
            await self._channel_repo.save(existing)
