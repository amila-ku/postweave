"""Unit tests for provider sync, webhook reconciliation and routing (ADR-016).

In-memory fakes implement only the port methods the use cases call; no
network or DB is involved.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest

from core.config import settings
from modules.channels.postforme.interface_adapters.postforme_gateway import PostForMeGateway
from modules.channels.postforme.interface_adapters.postforme_webhook import (
    secret_matches,
    translate_event,
)
from modules.channels.shared.entities.channel import Channel, ChannelStatus
from modules.channels.shared.entities.exceptions import UnsupportedPlatformError
from modules.channels.shared.interface_adapters.factory import (
    OAuthDispatcher,
    routed_provider,
)
from modules.channels.shared.use_cases.ports import ProviderAccount
from modules.channels.shared.use_cases.reconcile_provider_event import (
    AccountLostEvent,
    PostResultEvent,
    ReconcileProviderEventUseCase,
)
from modules.channels.shared.use_cases.sync_provider_channels import (
    SyncProviderChannelsInput,
    SyncProviderChannelsUseCase,
)
from modules.channels.twitter.interface_adapters.twitter_gateway import TwitterGateway
from modules.posts.entities.post import Post, PostStatus
from modules.posts.entities.post_channel import PostChannel, PostChannelStatus

# ---- Fakes -------------------------------------------------------------------


class FakeChannelRepo:
    """In-memory ChannelRepository stand-in."""

    def __init__(self) -> None:
        """Start with an empty store."""
        self.by_id: dict[UUID, Channel] = {}

    async def find_by_workspace_platform_external(
        self, *, workspace_id: UUID, platform: Any, external_account_id: str
    ) -> Channel | None:
        """Return the stored channel matching the identity triple."""
        for channel in self.by_id.values():
            if (
                channel.workspace_id == workspace_id
                and channel.platform == platform
                and channel.external_account_id == external_account_id
            ):
                return channel
        return None

    async def get_by_id(self, channel_id: UUID) -> Channel | None:
        """Return the channel by id, hiding soft-deleted rows."""
        channel = self.by_id.get(channel_id)
        return channel if channel is not None and channel.deleted_at is None else None

    async def get_by_provider_account_id(self, provider_account_id: str) -> Channel | None:
        """Return the channel linked to a provider account id."""
        for channel in self.by_id.values():
            if channel.provider_account_id == provider_account_id and channel.deleted_at is None:
                return channel
        return None

    async def save(self, channel: Channel) -> None:
        """Persist the channel into the store."""
        self.by_id[channel.id] = channel


class FakeProviderPort:
    """Stub ProviderAccountsPort with canned accounts."""

    def __init__(self, accounts: list[ProviderAccount]) -> None:
        """Seed canned accounts and a call log."""
        self._accounts = accounts
        self.calls: list[tuple[str, str]] = []

    async def list_accounts(self, *, tenant_id: str, network: str) -> list[ProviderAccount]:
        """Record the call; return the canned accounts."""
        self.calls.append((tenant_id, network))
        return list(self._accounts)


class FakePostChannelRepo:
    """In-memory PostChannelRepository stand-in."""

    def __init__(self) -> None:
        """Start empty."""
        self.by_provider: dict[str, PostChannel] = {}
        self.by_post: dict[UUID, list[PostChannel]] = {}

    async def get_by_provider_post_id(self, provider_post_id: str) -> PostChannel | None:
        """Return the row for a provider post id."""
        return self.by_provider.get(provider_post_id)

    async def list_by_post(self, post_id: UUID) -> list[PostChannel]:
        """Return sibling rows."""
        return list(self.by_post.get(post_id, []))

    async def save(self, post_channel: PostChannel) -> None:
        """No-op persist (rows are shared objects)."""


class FakePostRepo:
    """In-memory PostRepository stand-in."""

    def __init__(self, post: Post | None) -> None:
        """Seed the single post."""
        self.post = post

    async def get_by_id(self, post_id: UUID) -> Post | None:
        """Return the seeded post."""
        return self.post if self.post is not None and self.post.id == post_id else None

    async def save(self, post: Post) -> None:
        """Record the post."""
        self.post = post


def _account(**overrides: Any) -> ProviderAccount:
    """Build a sample provider account."""
    kwargs: dict[str, Any] = {
        "id": "spc_1",
        "network": "instagram",
        "username": "creator",
        "nickname": "Creator One",
        "profile_picture_url": "https://cdn.example.com/avatar.jpg",
        "network_unique_id": "1784",
        "is_active": True,
    }
    kwargs.update(overrides)
    return ProviderAccount(**kwargs)


# ---- Sync --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sync_creates_postforme_channel_with_sentinel_and_no_expiry() -> None:
    """New account -> ACTIVE postforme channel, sentinel token, NULL expiry."""
    repo = FakeChannelRepo()
    port = FakeProviderPort([_account()])
    use_case = SyncProviderChannelsUseCase(repo, port, provider="postforme")  # type: ignore[arg-type]
    workspace_id = uuid4()

    out = await use_case.execute(
        SyncProviderChannelsInput(workspace_id=workspace_id, platform="instagram")
    )

    assert port.calls == [(str(workspace_id), "instagram")]
    channel = out.channels[0]
    assert channel.provider == "postforme"
    assert channel.provider_account_id == "spc_1"
    assert channel.access_token == "spc_1"
    assert channel.refresh_token is None and channel.token_expires_at is None
    assert channel.external_account_id == "1784"
    assert channel.display_name == "Creator One"


@pytest.mark.asyncio
async def test_sync_moves_existing_direct_channel_to_provider() -> None:
    """Reconnecting an account via Post for Me re-points the existing row."""
    repo = FakeChannelRepo()
    workspace_id = uuid4()
    existing = Channel(
        id=uuid4(),
        workspace_id=workspace_id,
        platform="instagram",
        external_account_id="1784",
        access_token="old-direct-token",
        refresh_token="old-refresh",
        status=ChannelStatus.NEEDS_RECONNECT,
    )
    repo.by_id[existing.id] = existing
    use_case = SyncProviderChannelsUseCase(
        repo, FakeProviderPort([_account()]), provider="postforme"
    )  # type: ignore[arg-type]

    out = await use_case.execute(
        SyncProviderChannelsInput(workspace_id=workspace_id, platform="instagram")
    )

    assert out.channels[0].id == existing.id
    assert existing.provider == "postforme"
    assert existing.refresh_token is None
    assert existing.status == ChannelStatus.ACTIVE


@pytest.mark.asyncio
async def test_sync_flags_disconnected_account_for_reconnect() -> None:
    """A provider-side disconnected account flips its linked channel to NEEDS_RECONNECT."""
    repo = FakeChannelRepo()
    workspace_id = uuid4()
    linked = Channel(
        id=uuid4(),
        workspace_id=workspace_id,
        platform="instagram",
        external_account_id="1784",
        access_token="spc_1",
        provider="postforme",
        provider_account_id="spc_1",
    )
    repo.by_id[linked.id] = linked
    port = FakeProviderPort([_account(is_active=False)])
    use_case = SyncProviderChannelsUseCase(repo, port, provider="postforme")  # type: ignore[arg-type]

    out = await use_case.execute(
        SyncProviderChannelsInput(workspace_id=workspace_id, platform="instagram")
    )

    assert out.channels == []
    assert linked.status == ChannelStatus.NEEDS_RECONNECT


def test_sync_refuses_direct_provider() -> None:
    """Wiring the direct provider into sync is a programming error."""
    with pytest.raises(ValueError):
        SyncProviderChannelsUseCase(FakeChannelRepo(), FakeProviderPort([]), provider="direct")  # type: ignore[arg-type]


# ---- Routing -------------------------------------------------------------------


def test_default_routing_keeps_twitter_direct() -> None:
    """X stays on the direct integration; the rest go through Post for Me."""
    assert routed_provider("twitter") == "direct"
    assert {routed_provider(p) for p in ("instagram", "facebook", "tiktok")} == {"postforme"}


def test_dispatcher_resolves_by_stored_provider_and_routing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Existing channels use their stored provider; new ones follow routing."""
    dispatcher = OAuthDispatcher()
    assert isinstance(dispatcher.for_platform("instagram"), PostForMeGateway)
    assert isinstance(dispatcher.for_platform("twitter"), TwitterGateway)
    # An X channel connected through Post for Me keeps publishing there.
    assert isinstance(dispatcher.for_platform("twitter", "postforme"), PostForMeGateway)

    monkeypatch.setitem(settings.channel_provider_routing, "instagram", "direct")
    gateway = dispatcher.for_platform("instagram")
    assert not isinstance(gateway, PostForMeGateway)  # the direct placeholder


def test_sync_is_refused_for_platforms_routed_direct() -> None:
    """Twitter (direct) connects via the OAuth callback, not provider sync."""
    with pytest.raises(UnsupportedPlatformError):
        OAuthDispatcher().provider_accounts_for("twitter")


# ---- Webhook translation -------------------------------------------------------


def test_secret_matches_is_fail_closed() -> None:
    """Equal secrets match; empty configured or missing header never matches."""
    assert secret_matches("s3cret", "s3cret") is True
    assert secret_matches("wrong", "s3cret") is False
    assert secret_matches(None, "s3cret") is False
    assert secret_matches("", "") is False


def test_translate_post_result_success_and_failure() -> None:
    """social.post.result.created maps onto PostResultEvent."""
    ok = translate_event(
        {
            "event_type": "social.post.result.created",
            "data": {
                "id": "spr_1",
                "post_id": "sp_1",
                "social_account_id": "spc_1",
                "success": True,
                "error": None,
                "platform_data": {"id": "17890", "url": "https://ig/p/1"},
            },
        }
    )
    bad = translate_event(
        {
            "event_type": "social.post.result.created",
            "data": {"post_id": "sp_2", "success": False, "error": {"message": "Token expired"}},
        }
    )
    assert ok == PostResultEvent(
        provider="postforme",
        provider_post_id="sp_1",
        success=True,
        provider_account_id="spc_1",
        platform_post_id="17890",
        platform_url="https://ig/p/1",
        error=None,
    )
    assert isinstance(bad, PostResultEvent)
    assert bad.success is False and bad.error == "Token expired"


def test_translate_account_disconnected_and_ignored_events() -> None:
    """Only a disconnected account becomes AccountLostEvent; others are ignored."""
    lost = translate_event(
        {"event_type": "social.account.updated", "data": {"id": "spc_1", "status": "disconnected"}}
    )
    assert isinstance(lost, AccountLostEvent) and lost.provider_account_id == "spc_1"
    assert (
        translate_event(
            {"event_type": "social.account.updated", "data": {"id": "spc_1", "status": "connected"}}
        )
        is None
    )
    assert translate_event({"event_type": "social.post.created", "data": {"id": "sp_1"}}) is None
    assert translate_event({"event_type": "social.post.result.created", "data": "x"}) is None


# ---- Reconciliation --------------------------------------------------------------


def _reconcile_setup(
    *, pc_status: PostChannelStatus = PostChannelStatus.PUBLISHING
) -> tuple[ReconcileProviderEventUseCase, FakeChannelRepo, PostChannel, Channel, FakePostRepo]:
    """One publishing post-channel row linked to a postforme channel."""
    workspace_id = uuid4()
    channel = Channel(
        id=uuid4(),
        workspace_id=workspace_id,
        platform="instagram",
        external_account_id="1784",
        access_token="spc_1",
        provider="postforme",
        provider_account_id="spc_1",
    )
    channel_repo = FakeChannelRepo()
    channel_repo.by_id[channel.id] = channel
    post = Post(
        id=uuid4(), workspace_id=workspace_id, created_by=uuid4(), status=PostStatus.PUBLISHING
    )
    pc = PostChannel(
        id=uuid4(),
        post_id=post.id,
        channel_id=channel.id,
        status=pc_status,
        provider_post_id="sp_1",
    )
    pc_repo = FakePostChannelRepo()
    pc_repo.by_provider["sp_1"] = pc
    pc_repo.by_post[post.id] = [pc]
    post_repo = FakePostRepo(post)
    use_case = ReconcileProviderEventUseCase(
        channel_repo=channel_repo,  # type: ignore[arg-type]
        post_channel_repo=pc_repo,  # type: ignore[arg-type]
        post_repo=post_repo,  # type: ignore[arg-type]
    )
    return use_case, channel_repo, pc, channel, post_repo


def _result(**overrides: Any) -> PostResultEvent:
    """Build a success result event for sp_1/spc_1."""
    kwargs: dict[str, Any] = {
        "provider": "postforme",
        "provider_post_id": "sp_1",
        "success": True,
        "provider_account_id": "spc_1",
        "platform_post_id": "17890",
        "platform_url": "https://ig/p/1",
    }
    kwargs.update(overrides)
    return PostResultEvent(**kwargs)


@pytest.mark.asyncio
async def test_success_marks_published_and_repairs_parent_post() -> None:
    """Webhook success -> row PUBLISHED, parent post PUBLISHED; replay is a no-op."""
    use_case, _, pc, _, post_repo = _reconcile_setup()

    out = await use_case.apply_post_result(_result())
    again = await use_case.apply_post_result(_result())

    assert (out.handled, out.reason) == (True, "marked published")
    assert pc.status == PostChannelStatus.PUBLISHED
    assert pc.platform_post_id == "17890"
    assert post_repo.post is not None and post_repo.post.status == PostStatus.PUBLISHED
    assert again.reason == "already published"


@pytest.mark.asyncio
async def test_failure_marks_failed_once() -> None:
    """Webhook failure -> row FAILED with the error; replay is a no-op."""
    use_case, _, pc, _, _ = _reconcile_setup()

    out = await use_case.apply_post_result(_result(success=False, error="Token expired"))
    again = await use_case.apply_post_result(_result(success=False, error="Token expired"))

    assert out.reason == "marked failed"
    assert pc.status == PostChannelStatus.FAILED and pc.last_error == "Token expired"
    assert again.reason == "already failed"


@pytest.mark.asyncio
async def test_result_for_another_account_or_unknown_post_is_ignored() -> None:
    """Mismatched account ids and unknown post ids change nothing."""
    use_case, _, pc, _, _ = _reconcile_setup()

    mismatch = await use_case.apply_post_result(_result(provider_account_id="spc_other"))
    unknown = await use_case.apply_post_result(_result(provider_post_id="sp_unknown"))

    assert (mismatch.handled, mismatch.reason) == (False, "account mismatch")
    assert (unknown.handled, unknown.reason) == (False, "unknown provider post id")
    assert pc.status == PostChannelStatus.PUBLISHING


@pytest.mark.asyncio
async def test_account_lost_flips_needs_reconnect() -> None:
    """AccountLostEvent -> NEEDS_RECONNECT; unknown accounts are ignored."""
    use_case, _, _, channel, _ = _reconcile_setup()

    out = await use_case.apply_account_lost(
        AccountLostEvent(provider="postforme", provider_account_id="spc_1", reason="gone")
    )
    unknown = await use_case.apply_account_lost(
        AccountLostEvent(provider="postforme", provider_account_id="spc_x", reason="gone")
    )

    assert out.handled is True
    assert channel.status == ChannelStatus.NEEDS_RECONNECT
    assert unknown.handled is False
