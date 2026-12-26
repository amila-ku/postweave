"""Unit tests for :func:`resolve_targets`."""

from __future__ import annotations

from uuid import uuid4

import pytest

from modules.posts.entities.channel_targeting import TargetChannel, resolve_targets
from modules.posts.entities.exceptions import ChannelResolutionError


def _ch(platform: str, name: str = "acct", active: bool = True) -> TargetChannel:
    return TargetChannel(id=uuid4(), platform=platform, name=name, is_active=active)


def test_single_active_account_per_platform_is_used() -> None:
    ig, x = _ch("instagram"), _ch("twitter")
    assert resolve_targets(["instagram", "twitter"], [ig, x], []) == [ig, x]


def test_active_account_is_used_when_another_on_platform_needs_reconnect() -> None:
    good, stale = _ch("instagram", "good"), _ch("instagram", "stale", active=False)
    assert resolve_targets(["instagram"], [stale, good], []) == [good]


def test_several_active_accounts_must_be_chosen_and_are_listed() -> None:
    a, b = _ch("instagram", "brand"), _ch("instagram", "personal")
    with pytest.raises(ChannelResolutionError) as exc:
        resolve_targets(["instagram"], [a, b], [])
    assert "ask which one" in exc.value.detail
    assert str(a.id) in exc.value.detail and str(b.id) in exc.value.detail
    assert '"brand"' in exc.value.detail


def test_explicit_choice_resolves_ambiguity() -> None:
    a, b = _ch("instagram", "brand"), _ch("instagram", "personal")
    assert resolve_targets(["instagram"], [a, b], [b.id]) == [b]


def test_explicit_choice_may_pick_several_on_one_platform() -> None:
    a, b = _ch("instagram"), _ch("instagram")
    assert resolve_targets(["instagram"], [a, b], [a.id, b.id, a.id]) == [a, b]


def test_only_inactive_account_asks_to_reconnect() -> None:
    with pytest.raises(ChannelResolutionError, match="reconnected"):
        resolve_targets(["tiktok"], [_ch("tiktok", active=False)], [])


def test_no_account_on_platform() -> None:
    with pytest.raises(ChannelResolutionError, match="no Facebook account is connected"):
        resolve_targets(["facebook"], [_ch("twitter")], [])


def test_foreign_or_unknown_channel_id_is_rejected_without_detail() -> None:
    mine = _ch("twitter")
    foreign = uuid4()
    with pytest.raises(ChannelResolutionError) as exc:
        resolve_targets(["twitter"], [mine], [foreign])
    assert f"account {foreign} is not connected to this workspace" in exc.value.detail


def test_explicit_id_on_wrong_platform_is_rejected() -> None:
    x = _ch("twitter", "xacct")
    with pytest.raises(ChannelResolutionError, match="not among the platforms"):
        resolve_targets(["instagram"], [x, _ch("instagram")], [x.id])


def test_explicit_inactive_id_is_rejected() -> None:
    stale = _ch("instagram", active=False)
    with pytest.raises(ChannelResolutionError, match="reconnected"):
        resolve_targets(["instagram"], [stale], [stale.id])


def test_all_problems_reported_together_and_nothing_partial() -> None:
    ok = _ch("twitter")
    with pytest.raises(ChannelResolutionError) as exc:
        resolve_targets(["twitter", "instagram", "tiktok"], [ok, _ch("tiktok", active=False)], [])
    assert "Instagram" in exc.value.detail and "TikTok" in exc.value.detail
