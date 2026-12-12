"""Channel domain entity — Layer 1.

Pure Python dataclass. Mirrors :class:`ChannelORM` but is constructed by the
repository **after** OAuth tokens have been decrypted, so use cases see
plaintext ``access_token`` / ``refresh_token``. The repository encrypts them
again before writing back to the database.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Literal
from uuid import UUID

Platform = Literal["instagram", "facebook", "tiktok", "twitter"]
"""The four social platforms supported in Phase 1."""

ChannelProvider = Literal["direct", "postforme"]
"""Who holds the platform OAuth tokens for this channel (ADR-016).

``direct`` — we hold encrypted platform tokens from our own platform app
(X/Twitter today; any platform once its direct integration is built).
``postforme`` — Post for Me holds the tokens; we store only the Post for Me
social-account id (``spc_...``).

Stored per channel row, so one platform can have channels on different
providers at once (e.g. while migrating a platform to a direct integration).
"""

PROVIDER_MANAGED: frozenset[str] = frozenset({"postforme"})
"""Providers whose channels hold a provider account id instead of tokens."""

SUPPORTED_PLATFORMS: tuple[Platform, ...] = ("instagram", "facebook", "tiktok", "twitter")


class ChannelStatus(str, Enum):
    """Lifecycle state of a connected channel.

    - ``ACTIVE``: usable for publishing.
    - ``NEEDS_RECONNECT``: token refresh failed, user must reconnect.
    - ``DISCONNECTED``: user soft-deleted the channel.
    """

    ACTIVE = "ACTIVE"
    NEEDS_RECONNECT = "NEEDS_RECONNECT"
    DISCONNECTED = "DISCONNECTED"


@dataclass
class Channel:
    """A single connected social account.

    Tokens stored on this entity are the **decrypted plaintext** values; the
    repository handles the Fernet round-trip transparently.

    Attributes:
        id: Time-ordered UUID primary key.
        workspace_id: Owning workspace.
        platform: One of ``instagram``, ``facebook``, ``tiktok``, ``twitter``.
        external_account_id: Platform-side account id (eg. a Twitter user id).
        display_name: Human-readable account name surfaced in the UI.
        avatar_url: Avatar image url surfaced in the UI.
        access_token: Decrypted OAuth access token (never persist plaintext).
        refresh_token: Decrypted OAuth refresh token (optional).
        token_expires_at: When the access token expires (UTC-aware).
        scopes: Granted OAuth scopes.
        status: :class:`ChannelStatus`.
        provider: ``direct`` (we hold tokens) or ``postforme`` (ADR-016).
        provider_account_id: Provider social-account id when provider-managed
            (``provider != "direct"``); ``access_token`` then holds the same
            value as an encrypted sentinel (see repositories mapping).
        tiktok_account_type: ``creator`` / ``business`` for TikTok (ADR-013).
        twitter_tier: ``free`` / ``basic`` / ``pro`` for Twitter (§8.4).
        last_refresh_attempt_at: When we last tried to refresh tokens.
        last_refresh_error: Free-text reason the last refresh failed.
        needs_reconnect_at: When the channel entered NEEDS_RECONNECT.
        created_at / updated_at: Audit timestamps.
        deleted_at / deletion_scheduled_at: Soft-delete grace pattern (ADR-009).
    """

    id: UUID
    workspace_id: UUID
    platform: Platform
    external_account_id: str
    access_token: str
    display_name: str | None = None
    avatar_url: str | None = None
    refresh_token: str | None = None
    token_expires_at: datetime | None = None
    scopes: list[str] = field(default_factory=list)
    status: ChannelStatus = ChannelStatus.ACTIVE
    provider: ChannelProvider = "direct"
    provider_account_id: str | None = None
    tiktok_account_type: Literal["creator", "business"] | None = None
    twitter_tier: Literal["free", "basic", "pro"] | None = None
    last_refresh_attempt_at: datetime | None = None
    last_refresh_error: str | None = None
    needs_reconnect_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None
    deletion_scheduled_at: datetime | None = None

    # ---- Domain operations -------------------------------------------------

    def mark_needs_reconnect(self, reason: str) -> None:
        """Flip status to NEEDS_RECONNECT and record the failure reason.

        Args:
            reason: Free-text explanation surfaced in the user's reconnect UI.
        """
        now = datetime.now(UTC)
        self.status = ChannelStatus.NEEDS_RECONNECT
        self.needs_reconnect_at = now
        self.last_refresh_attempt_at = now
        self.last_refresh_error = reason

    def apply_refreshed_tokens(
        self,
        access: str,
        refresh: str | None,
        expires_at: datetime | None,
    ) -> None:
        """Apply a freshly refreshed token pair.

        Clears the failure state and flips the channel back to ACTIVE.

        Args:
            access: New decrypted access token.
            refresh: Optional new refresh token (some platforms rotate it).
            expires_at: When the new access token expires (UTC-aware).
        """
        self.access_token = access
        if refresh is not None:
            self.refresh_token = refresh
        self.token_expires_at = expires_at
        self.status = ChannelStatus.ACTIVE
        self.last_refresh_attempt_at = datetime.now(UTC)
        self.last_refresh_error = None
        self.needs_reconnect_at = None

    def mark_disconnected(self) -> None:
        """Soft-disconnect: flip status and stamp ``deleted_at``."""
        now = datetime.now(UTC)
        self.status = ChannelStatus.DISCONNECTED
        self.deleted_at = now

    @property
    def is_active(self) -> bool:
        """Return ``True`` if the channel is usable for publishing."""
        return self.status == ChannelStatus.ACTIVE and self.deleted_at is None
