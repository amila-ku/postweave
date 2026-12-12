"""SQLAlchemy implementations of the channels module ports — Layer 3.

The repositories translate between :class:`ChannelORM` /
:class:`OAuthStateORM` rows (Layer 4) and the pure-Python entities
(:class:`Channel`, :class:`OAuthState`) consumed by use cases (Layer 2).

OAuth tokens are encrypted on save and decrypted on read via
:func:`core.security.get_token_encryption` so use cases see plaintext only.
"""

from __future__ import annotations

from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import TokenEncryption, get_token_encryption

from ..entities.channel import Channel, ChannelProvider, ChannelStatus, Platform
from ..entities.oauth_state import OAuthState
from ..frameworks.orm_models import ChannelORM, OAuthStateORM
from ..use_cases.ports import ChannelRepository, OAuthStateRepository


class SQLAlchemyChannelRepository(ChannelRepository):
    """SQLAlchemy-backed :class:`ChannelRepository` implementation.

    Args:
        session: An async SQLAlchemy session (per-request via Depends).
        encryption: Optional :class:`TokenEncryption` instance — defaults to
            the process-wide singleton from :func:`get_token_encryption`.
    """

    def __init__(
        self,
        session: AsyncSession,
        encryption: TokenEncryption | None = None,
    ) -> None:
        self._session = session
        self._encryption = encryption or get_token_encryption()

    # ---- Reads -------------------------------------------------------------

    async def get_by_id(self, channel_id: UUID) -> Channel | None:
        """Return an ACTIVE/NEEDS_RECONNECT channel by id, ``None`` if soft-deleted."""
        stmt = select(ChannelORM).where(
            ChannelORM.id == channel_id,
            ChannelORM.deleted_at.is_(None),
        )
        result = await self._session.execute(stmt)
        orm = result.scalar_one_or_none()
        return self._to_entity(orm) if orm is not None else None

    async def get_by_id_including_deleted(self, channel_id: UUID) -> Channel | None:
        """Return a channel by id including soft-deleted rows."""
        orm = await self._session.get(ChannelORM, channel_id)
        return self._to_entity(orm) if orm is not None else None

    async def list_for_workspace(self, workspace_id: UUID) -> list[Channel]:
        """Return non-deleted channels for the workspace, newest first."""
        stmt = (
            select(ChannelORM)
            .where(
                ChannelORM.workspace_id == workspace_id,
                ChannelORM.deleted_at.is_(None),
            )
            .order_by(ChannelORM.created_at.desc())
        )
        result = await self._session.execute(stmt)
        return [self._to_entity(orm) for orm in result.scalars().all()]

    async def find_by_workspace_platform_external(
        self,
        *,
        workspace_id: UUID,
        platform: Platform,
        external_account_id: str,
    ) -> Channel | None:
        """Find an existing (possibly soft-deleted) channel for the identity."""
        stmt = select(ChannelORM).where(
            ChannelORM.workspace_id == workspace_id,
            ChannelORM.platform == platform,
            ChannelORM.external_account_id == external_account_id,
        )
        result = await self._session.execute(stmt)
        orm = result.scalar_one_or_none()
        return self._to_entity(orm) if orm is not None else None

    async def get_by_provider_account_id(self, provider_account_id: str) -> Channel | None:
        """Return the channel linked to a provider account id (ADR-016 webhook)."""
        stmt = select(ChannelORM).where(
            ChannelORM.provider_account_id == provider_account_id,
            ChannelORM.deleted_at.is_(None),
        )
        result = await self._session.execute(stmt)
        orm = result.scalar_one_or_none()
        return self._to_entity(orm) if orm is not None else None

    async def list_expiring_soon(
        self,
        *,
        before: datetime,
        platforms: tuple[Platform, ...] | None = None,
    ) -> list[Channel]:
        """Return active channels whose ``token_expires_at`` is before ``before``."""
        stmt = select(ChannelORM).where(
            ChannelORM.deleted_at.is_(None),
            ChannelORM.status == ChannelStatus.ACTIVE.value,
            ChannelORM.token_expires_at.is_not(None),
            ChannelORM.token_expires_at < before,
        )
        if platforms:
            stmt = stmt.where(ChannelORM.platform.in_(list(platforms)))
        result = await self._session.execute(stmt)
        return [self._to_entity(orm) for orm in result.scalars().all()]

    # ---- Writes ------------------------------------------------------------

    async def save(self, channel: Channel) -> None:
        """Insert or update the given channel, encrypting tokens at rest."""
        orm = await self._session.get(ChannelORM, channel.id)
        if orm is None:
            orm = ChannelORM(id=channel.id)
            self._session.add(orm)
        self._apply_to_orm(channel, orm)
        await self._session.flush()

    # ---- Mapping -----------------------------------------------------------

    def _to_entity(self, orm: ChannelORM) -> Channel:
        """Map a :class:`ChannelORM` row to a :class:`Channel` entity.

        Decrypts tokens here — callers see plaintext.
        """
        access = self._encryption.decrypt(orm.encrypted_access_token)
        refresh = (
            self._encryption.decrypt(orm.encrypted_refresh_token)
            if orm.encrypted_refresh_token
            else None
        )
        return Channel(
            id=orm.id,
            workspace_id=orm.workspace_id,
            platform=cast(Platform, orm.platform),
            external_account_id=orm.external_account_id,
            display_name=orm.display_name,
            avatar_url=orm.avatar_url,
            access_token=access,
            refresh_token=refresh,
            token_expires_at=orm.token_expires_at,
            scopes=list(orm.scopes or []),
            status=ChannelStatus(orm.status),
            provider=cast(ChannelProvider, orm.provider or "direct"),
            provider_account_id=orm.provider_account_id,
            tiktok_account_type=orm.tiktok_account_type,  # type: ignore[arg-type]
            twitter_tier=orm.twitter_tier,  # type: ignore[arg-type]
            last_refresh_attempt_at=orm.last_refresh_attempt_at,
            last_refresh_error=orm.last_refresh_error,
            needs_reconnect_at=orm.needs_reconnect_at,
            created_at=orm.created_at,
            updated_at=orm.updated_at,
            deleted_at=orm.deleted_at,
            deletion_scheduled_at=orm.deletion_scheduled_at,
        )

    def _apply_to_orm(self, channel: Channel, orm: ChannelORM) -> None:
        """Copy the entity fields onto the ORM row, encrypting tokens."""
        orm.workspace_id = channel.workspace_id
        orm.platform = channel.platform
        orm.external_account_id = channel.external_account_id
        orm.display_name = channel.display_name
        orm.avatar_url = channel.avatar_url
        orm.encrypted_access_token = self._encryption.encrypt(channel.access_token)
        orm.encrypted_refresh_token = (
            self._encryption.encrypt(channel.refresh_token) if channel.refresh_token else None
        )
        orm.token_expires_at = channel.token_expires_at
        orm.scopes = list(channel.scopes)
        orm.status = channel.status.value
        orm.provider = channel.provider
        # ADR-016 sentinel: for provider-managed channels ``access_token``
        # holds the provider social-account id (encrypted like every token);
        # the real platform tokens live with the provider, never here.
        orm.provider_account_id = channel.provider_account_id
        orm.tiktok_account_type = channel.tiktok_account_type
        orm.twitter_tier = channel.twitter_tier
        orm.last_refresh_attempt_at = channel.last_refresh_attempt_at
        orm.last_refresh_error = channel.last_refresh_error
        orm.needs_reconnect_at = channel.needs_reconnect_at
        orm.deleted_at = channel.deleted_at
        orm.deletion_scheduled_at = channel.deletion_scheduled_at


class SQLAlchemyOAuthStateRepository(OAuthStateRepository):
    """SQLAlchemy-backed :class:`OAuthStateRepository` implementation."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, state: OAuthState) -> None:
        """Insert (or upsert) an OAuth state row."""
        orm = await self._session.get(OAuthStateORM, state.id)
        if orm is None:
            orm = OAuthStateORM(id=state.id)
            self._session.add(orm)
        orm.user_id = state.user_id
        orm.workspace_id = state.workspace_id
        orm.platform = state.platform
        orm.state = state.state
        orm.code_verifier = state.code_verifier
        orm.consumed = state.consumed
        orm.expires_at = state.expires_at
        await self._session.flush()

    async def get_by_state(self, state: str) -> OAuthState | None:
        """Find an OAuth state row by its provider ``state`` token."""
        stmt = select(OAuthStateORM).where(OAuthStateORM.state == state)
        result = await self._session.execute(stmt)
        orm = result.scalar_one_or_none()
        if orm is None:
            return None
        return OAuthState(
            id=orm.id,
            user_id=orm.user_id,
            workspace_id=orm.workspace_id,
            platform=cast(Platform, orm.platform),
            state=orm.state,
            code_verifier=orm.code_verifier,
            consumed=orm.consumed,
            expires_at=orm.expires_at,
            created_at=orm.created_at,
        )

    async def mark_consumed(self, state_id: UUID) -> None:
        """Flip ``consumed=True`` on the row, no-op if missing."""
        orm = await self._session.get(OAuthStateORM, state_id)
        if orm is None:
            return
        orm.consumed = True
        await self._session.flush()
