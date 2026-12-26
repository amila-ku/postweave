"""Unit tests for the shared platform and timezone helpers."""

from __future__ import annotations

import pytest

from shared.platforms import (
    PLATFORM_CHAR_LIMITS,
    PLATFORM_LABELS,
    SUPPORTED_PLATFORMS,
    platform_label,
)
from shared.timezones import resolve_zone


def test_every_platform_has_a_label_and_limit() -> None:
    assert set(PLATFORM_LABELS) == set(PLATFORM_CHAR_LIMITS) == set(SUPPORTED_PLATFORMS)
    assert platform_label("twitter") == "X" and platform_label("other") == "other"


def test_resolve_zone_returns_known_zone() -> None:
    assert resolve_zone("Asia/Colombo").key == "Asia/Colombo"


@pytest.mark.parametrize("name", [None, "", "Mars/Olympus", "../etc/passwd"])
def test_resolve_zone_falls_back_to_utc(name: str | None) -> None:
    assert resolve_zone(name).key == "UTC"
