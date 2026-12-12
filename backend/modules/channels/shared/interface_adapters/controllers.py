"""Controllers — translate HTTP/router input into use case input DTOs.

Layer 3 glue. Controllers contain no business logic; they wire arguments,
invoke the use case, and return the output DTO. Presenters convert that
DTO into the API response schema.
"""

from __future__ import annotations

from uuid import UUID

from ..entities.channel import Platform
from ..use_cases.complete_oauth import (
    CompleteOAuthInput,
    CompleteOAuthOutput,
    CompleteOAuthUseCase,
)
from ..use_cases.disconnect_channel import (
    DisconnectChannelInput,
    DisconnectChannelOutput,
    DisconnectChannelUseCase,
)
from ..use_cases.init_oauth import InitOAuthInput, InitOAuthOutput, InitOAuthUseCase
from ..use_cases.list_channels import (
    ListChannelsInput,
    ListChannelsOutput,
    ListChannelsUseCase,
)
from ..use_cases.refresh_channel_token import (
    RefreshChannelTokenInput,
    RefreshChannelTokenOutput,
    RefreshChannelTokenUseCase,
)
from ..use_cases.sync_provider_channels import (
    SyncProviderChannelsInput,
    SyncProviderChannelsOutput,
    SyncProviderChannelsUseCase,
)


class InitOAuthController:
    """Begin an OAuth flow (`POST /channels/{platform}/connect`)."""

    def __init__(self, use_case: InitOAuthUseCase) -> None:
        self._use_case = use_case

    async def handle(
        self,
        *,
        user_id: UUID,
        workspace_id: UUID,
        platform: Platform,
    ) -> InitOAuthOutput:
        """Invoke the use case with the dependency-injected ports."""
        return await self._use_case.execute(
            InitOAuthInput(
                user_id=user_id,
                workspace_id=workspace_id,
                platform=platform,
            )
        )


class CompleteOAuthController:
    """Handle the OAuth provider callback (`GET /channels/{platform}/callback`)."""

    def __init__(self, use_case: CompleteOAuthUseCase) -> None:
        self._use_case = use_case

    async def handle(
        self,
        *,
        platform: Platform,
        code: str,
        state: str,
    ) -> CompleteOAuthOutput:
        """Invoke the callback use case."""
        return await self._use_case.execute(
            CompleteOAuthInput(platform=platform, code=code, state=state)
        )


class ListChannelsController:
    """List channels for a workspace (`GET /channels`)."""

    def __init__(self, use_case: ListChannelsUseCase) -> None:
        self._use_case = use_case

    async def handle(self, *, workspace_id: UUID) -> ListChannelsOutput:
        """Invoke the list use case."""
        return await self._use_case.execute(ListChannelsInput(workspace_id=workspace_id))


class DisconnectChannelController:
    """Soft-disconnect a channel (`DELETE /channels/{id}`)."""

    def __init__(self, use_case: DisconnectChannelUseCase) -> None:
        self._use_case = use_case

    async def handle(self, *, channel_id: UUID, workspace_id: UUID) -> DisconnectChannelOutput:
        """Invoke the disconnect use case."""
        return await self._use_case.execute(
            DisconnectChannelInput(channel_id=channel_id, workspace_id=workspace_id)
        )


class RefreshChannelTokenController:
    """Force a token refresh (`POST /channels/{id}/refresh`) — debug endpoint."""

    def __init__(self, use_case: RefreshChannelTokenUseCase) -> None:
        self._use_case = use_case

    async def handle(self, *, channel_id: UUID) -> RefreshChannelTokenOutput:
        """Invoke the refresh use case."""
        return await self._use_case.execute(RefreshChannelTokenInput(channel_id=channel_id))


class SyncProviderChannelsController:
    """Sync provider-held accounts (`POST /channels/{platform}/sync`, ADR-016)."""

    def __init__(self, use_case: SyncProviderChannelsUseCase) -> None:
        self._use_case = use_case

    async def handle(self, *, workspace_id: UUID, platform: Platform) -> SyncProviderChannelsOutput:
        """Invoke the sync use case."""
        return await self._use_case.execute(
            SyncProviderChannelsInput(workspace_id=workspace_id, platform=platform)
        )
