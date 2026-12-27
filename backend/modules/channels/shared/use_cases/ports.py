"""Abstract output ports for the channels module — Layer 2.

These ABCs are the dependency-inversion seam between use cases (Layer 2) and
the SQLAlchemy / httpx implementations (Layer 3). Use cases depend on these
abstractions only; concrete classes are wired by FastAPI ``Depends()`` at
runtime.

Notable cross-module port:

``ChannelPublisherPort`` is also imported by the scheduler module — it is
the contract through which the scheduler hands a ``PostChannel`` to the
correct platform gateway. The shape is fixed and must remain stable.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from ..entities.channel import Channel, Platform
from ..entities.oauth_state import OAuthState

# ---- Common DTOs ------------------------------------------------------------


@dataclass(frozen=True)
class OAuthTokens:
    """Token bundle returned by :meth:`ChannelOAuthPort.exchange_code` /
    :meth:`ChannelOAuthPort.refresh`.

    Attributes:
        access_token: Plaintext access token (caller encrypts at rest).
        refresh_token: Plaintext refresh token, if the provider issued one.
        expires_at: UTC-aware expiry of the access token, if known.
        scopes: Granted OAuth scopes.
        external_account_id: Platform-side account identifier.
        display_name: Optional account display name fetched from the provider.
        avatar_url: Optional avatar URL fetched from the provider.
    """

    access_token: str
    refresh_token: str | None
    expires_at: datetime | None
    scopes: list[str] = field(default_factory=list)
    external_account_id: str = ""
    display_name: str | None = None
    avatar_url: str | None = None


@dataclass(frozen=True)
class PublishResult:
    """Outcome of a single per-channel publish attempt.

    This is the contract the scheduler relies on. **Do not change the
    field names or types** without coordinating with the scheduler agent.

    Attributes:
        success: Whether the publish succeeded.
        platform_post_id: ID the platform returned for the new post.
        platform_url: Public URL of the new post when available.
        error: Free-text reason on failure (``None`` on success).
        retry_after: Seconds to defer a retry by, e.g. on 429. ``None`` if
            the failure is not retriable / no hint was given.
        provider_post_id: Unified-provider post id (Post for Me ``sp_...``)
            when the publish went through one, so the scheduler persists it
            for webhook reconciliation even when the attempt times out.
            ``None`` for direct gateways. Optional, additive field.
    """

    success: bool
    platform_post_id: str | None = None
    platform_url: str | None = None
    error: str | None = None
    retry_after: int | None = None
    provider_post_id: str | None = None


# ---- Repository ports -------------------------------------------------------


class ChannelRepository(ABC):
    """Persistence port for :class:`Channel` aggregates.

    Implementations must encrypt / decrypt OAuth tokens transparently — use
    cases see plaintext on read and write plaintext to the entity.
    """

    @abstractmethod
    async def get_by_id(self, channel_id: UUID) -> Channel | None:
        """Return an active channel by id, or ``None`` if missing/soft-deleted."""

    @abstractmethod
    async def get_by_id_including_deleted(self, channel_id: UUID) -> Channel | None:
        """Return a channel by id including soft-deleted rows (admin / disconnect path)."""

    @abstractmethod
    async def save(self, channel: Channel) -> None:
        """Insert or update the given channel, encrypting tokens at rest."""

    @abstractmethod
    async def list_for_workspace(self, workspace_id: UUID) -> list[Channel]:
        """Return all non-deleted channels for the workspace."""

    @abstractmethod
    async def find_by_workspace_platform_external(
        self,
        *,
        workspace_id: UUID,
        platform: Platform,
        external_account_id: str,
    ) -> Channel | None:
        """Return the (possibly soft-deleted) row for an existing OAuth identity."""

    @abstractmethod
    async def get_by_provider_account_id(self, provider_account_id: str) -> Channel | None:
        """Return the channel linked to a provider account id (ADR-016 webhook)."""

    @abstractmethod
    async def list_expiring_soon(
        self,
        *,
        before: datetime,
        platforms: tuple[Platform, ...] | None = None,
    ) -> list[Channel]:
        """Return active channels whose ``token_expires_at`` < ``before``.

        Used by :func:`enqueue_due_refreshes` to feed the 4-hourly refresh pass.
        Pass ``platforms`` to limit (eg. TikTok needs a tighter window).
        """


class OAuthStateRepository(ABC):
    """Persistence port for :class:`OAuthState` CSRF tokens."""

    @abstractmethod
    async def save(self, state: OAuthState) -> None:
        """Insert the given OAuth state row."""

    @abstractmethod
    async def get_by_state(self, state: str) -> OAuthState | None:
        """Return the state row matching the provider ``state`` parameter."""

    @abstractmethod
    async def mark_consumed(self, state_id: UUID) -> None:
        """Flip ``consumed=True`` after a successful code exchange."""


# ---- Gateway ports ----------------------------------------------------------


class ChannelOAuthPort(ABC):
    """Per-platform OAuth operations (authorize URL, exchange code, refresh)."""

    @abstractmethod
    async def build_authorize_url(
        self,
        state: str,
        code_verifier: str | None,
        tenant_id: str | None = None,
    ) -> str:
        """Return the provider's hosted authorize URL.

        Args:
            state: The CSRF state we will validate on callback.
            code_verifier: PKCE verifier (Twitter). Implementations that
                don't need PKCE ignore it.
            tenant_id: Our workspace id, used by provider gateways to scope
                the connected account (Post for Me ``external_id``, ADR-016).
                Direct gateways ignore it. Async because a provider's
                auth-url is itself an API call.
        """

    @abstractmethod
    async def exchange_code(self, code: str, code_verifier: str | None) -> OAuthTokens:
        """Exchange an authorization code for an :class:`OAuthTokens` bundle."""

    @abstractmethod
    async def refresh(self, refresh_token: str) -> OAuthTokens:
        """Exchange a refresh token for a fresh :class:`OAuthTokens` bundle."""

    async def revoke(self, access_token: str) -> None:
        """Optionally revoke a token on the platform side.

        Default is a no-op so platforms without a revocation endpoint don't
        need to override. Best-effort only — callers must not depend on this.
        """
        return


class ChannelPublisherPort(ABC):
    """Per-platform publishing operation.

    The scheduler hands us a ``PostChannel`` row id; we load the post + channel
    via repositories, transform the content variant for our platform, and
    publish. The returned :class:`PublishResult` is what the scheduler writes
    back to the ``post_channels`` row.
    """

    @abstractmethod
    async def publish_post_channel(self, post_channel_id: UUID) -> PublishResult:
        """Publish a single ``post_channels`` row.

        Args:
            post_channel_id: The ID of the ``post_channels`` row to publish.

        Returns:
            :class:`PublishResult` describing success or failure.
        """


# ---- Provider-managed accounts (ADR-016: Post for Me) -----------------------


@dataclass(frozen=True)
class ProviderAccount:
    """One social account held by a unified provider (Post for Me).

    ``id`` is the provider's social-account id (our
    ``Channel.provider_account_id``); ``network_unique_id`` is the platform's
    own user/page id when the provider exposes it.
    """

    id: str
    network: str
    username: str | None = None
    nickname: str | None = None
    profile_picture_url: str | None = None
    network_unique_id: str | None = None
    is_active: bool = True


class ProviderAccountsPort(ABC):
    """Unified-provider account operations (ADR-016).

    Implemented by provider gateways (Post for Me). Direct gateways never
    implement it — their tokens stay in our own OAuth flow, and the
    dispatcher uses ``isinstance`` on this port to tell the two apart.
    """

    @abstractmethod
    async def list_accounts(self, *, tenant_id: str, network: str) -> list[ProviderAccount]:
        """List all accounts the provider holds for our workspace + platform.

        Args:
            tenant_id: Our workspace id (resolved server-side from the JWT).
            network: Our platform literal (``instagram`` / ``twitter`` / ...).
        """

    @abstractmethod
    async def disconnect_account(self, account_id: str) -> None:
        """Disconnect an account at the provider (drops its tokens there)."""

    @abstractmethod
    async def check_health(self, account_id: str) -> bool:
        """Return whether the provider still considers the account connected."""
