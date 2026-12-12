"""Reconcile normalized unified-provider events — Layer 2 (ADR-016).

Webhook payloads differ per provider (Post for Me today, others later), but
what we do with them does not: a post finished (or failed) on the platform, or a
connected account lost its authorization. Vendor-specific adapters verify
and translate their payloads into :class:`PostResultEvent` /
:class:`AccountLostEvent`; this use case applies them.

Rows are resolved solely by ids we stored ourselves (``provider_post_id`` /
``provider_account_id``) — payload tenant or workspace claims are never
trusted. Every branch is idempotent: duplicate or out-of-order delivery is a
no-op once a row is terminal.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from core.telemetry import get_logger
from modules.posts.entities.post import PostStatus
from modules.posts.entities.post_channel import PostChannelStatus
from modules.posts.use_cases.ports import PostChannelRepository, PostRepository

from ..entities.channel import ChannelStatus
from .ports import ChannelRepository

logger = get_logger(__name__)


@dataclass(frozen=True)
class PostResultEvent:
    """A provider reports the outcome of publishing one post to one account.

    Attributes:
        provider: Provider name, e.g. ``postforme`` (logging / sanity checks).
        provider_post_id: The provider's post id we stored on the row.
        success: Whether the platform publish succeeded.
        provider_account_id: The provider account the result belongs to, when
            the payload says; used to reject results for another account.
        platform_post_id: The platform's own post id, when known.
        platform_url: Public URL of the platform post, when known.
        error: Human-readable failure reason.
    """

    provider: str
    provider_post_id: str
    success: bool
    provider_account_id: str | None = None
    platform_post_id: str | None = None
    platform_url: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class AccountLostEvent:
    """A provider reports that a connected account can no longer publish."""

    provider: str
    provider_account_id: str
    reason: str


@dataclass
class ReconcileOutput:
    """Whether anything was reconciled, and why not if not."""

    handled: bool
    reason: str


class ReconcileProviderEventUseCase:
    """Apply normalized provider events to ``post_channels`` / ``channels``."""

    def __init__(
        self,
        *,
        channel_repo: ChannelRepository,
        post_channel_repo: PostChannelRepository,
        post_repo: PostRepository,
    ) -> None:
        """Wire the use case with its repositories."""
        self._channel_repo = channel_repo
        self._post_channel_repo = post_channel_repo
        self._post_repo = post_repo

    async def apply_post_result(self, event: PostResultEvent) -> ReconcileOutput:
        """Mark the matching post-channel published or failed."""
        post_channel = await self._post_channel_repo.get_by_provider_post_id(event.provider_post_id)
        if post_channel is None:
            logger.info(
                "provider.webhook_unknown_post",
                provider=event.provider,
                provider_post_id=event.provider_post_id,
            )
            return ReconcileOutput(handled=False, reason="unknown provider post id")

        if event.provider_account_id:
            channel = await self._channel_repo.get_by_id(post_channel.channel_id)
            expected = channel.provider_account_id if channel else None
            if expected and expected != event.provider_account_id:
                logger.warning(
                    "provider.webhook_account_mismatch",
                    provider=event.provider,
                    provider_post_id=event.provider_post_id,
                )
                return ReconcileOutput(handled=False, reason="account mismatch")

        if post_channel.status == PostChannelStatus.PUBLISHED:
            return ReconcileOutput(handled=True, reason="already published")

        if event.success:
            post_channel.mark_published(
                event.platform_post_id or post_channel.platform_post_id or event.provider_post_id,
                event.platform_url or post_channel.platform_url,
            )
            await self._post_channel_repo.save(post_channel)
            await self._repair_parent_post(post_channel.post_id)
            return ReconcileOutput(handled=True, reason="marked published")

        if post_channel.status == PostChannelStatus.FAILED:
            return ReconcileOutput(handled=True, reason="already failed")
        post_channel.mark_attempt(error=event.error or f"{event.provider} reported a publish error")
        await self._post_channel_repo.save(post_channel)
        return ReconcileOutput(handled=True, reason="marked failed")

    async def apply_account_lost(self, event: AccountLostEvent) -> ReconcileOutput:
        """Flip the linked channel to NEEDS_RECONNECT."""
        channel = await self._channel_repo.get_by_provider_account_id(event.provider_account_id)
        if channel is None or channel.provider != event.provider:
            return ReconcileOutput(handled=False, reason="unknown provider account id")
        if channel.status != ChannelStatus.DISCONNECTED:
            channel.mark_needs_reconnect(event.reason)
            await self._channel_repo.save(channel)
        return ReconcileOutput(handled=True, reason="marked needs reconnect")

    async def _repair_parent_post(self, post_id: UUID) -> None:
        """Publish the parent post when every channel is now published.

        ``Post.mark_published`` only permits PUBLISHING -> PUBLISHED; a post
        the scheduler already finalized as FAILED (e.g. a poll timeout) is
        left untouched and logged — the channel row is the source of truth.
        """
        post = await self._post_repo.get_by_id(post_id)
        if post is None:
            return
        if post.status == PostStatus.PUBLISHING:
            siblings = await self._post_channel_repo.list_by_post(post_id)
            if siblings and all(s.status == PostChannelStatus.PUBLISHED for s in siblings):
                post.mark_published()
                await self._post_repo.save(post)
        elif post.status == PostStatus.FAILED:
            logger.warning("provider.webhook_channel_published_post_failed", post_id=str(post_id))
