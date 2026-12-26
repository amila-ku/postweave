"""Unit tests for the per-platform publishing rules."""

from __future__ import annotations

from uuid import uuid4

import pytest

from modules.posts.entities.exceptions import (
    ContentTooLongError,
    EmptyContentError,
    MediaNotAttachableError,
    UnsupportedPlatformError,
)
from modules.posts.entities.publish_rules import (
    PostableMedia,
    build_platform_texts,
    check_media,
    check_media_required,
    dedupe_ids,
    normalize_platforms,
    normalize_text,
    weighted_length,
)


def test_normalize_platforms_lowercases_and_dedupes() -> None:
    assert normalize_platforms(["Twitter", "instagram", "twitter"]) == ["twitter", "instagram"]


@pytest.mark.parametrize("bad", [["x"], ["linkedin"], []])
def test_normalize_platforms_rejects_unknown_or_empty(bad: list[str]) -> None:
    with pytest.raises(UnsupportedPlatformError):
        normalize_platforms(bad)


def test_normalize_text() -> None:
    assert normalize_text("  e\u0301\r\nhi  ") == "\u00e9\nhi"


def test_text_at_limit_passes_and_over_limit_fails_listing_each_platform() -> None:
    assert build_platform_texts(["twitter"], "a" * 280, {}) == {"twitter": "a" * 280}
    with pytest.raises(ContentTooLongError) as exc:
        build_platform_texts(["twitter", "instagram"], "a" * 281, {"instagram": "b" * 2201})
    assert "X is 281" in exc.value.detail and "Instagram is 2201" in exc.value.detail


def test_override_replaces_default_text() -> None:
    texts = build_platform_texts(["twitter", "facebook"], "long default", {"twitter": "short"})
    assert texts == {"twitter": "short", "facebook": "long default"}


def test_override_for_untargeted_platform_is_rejected() -> None:
    with pytest.raises(UnsupportedPlatformError, match="TikTok"):
        build_platform_texts(["twitter"], "hi", {"tiktok": "hey"})


def test_empty_text_is_rejected() -> None:
    with pytest.raises(EmptyContentError):
        build_platform_texts(["twitter"], "   ", {})


def test_media_required_for_instagram_and_tiktok() -> None:
    with pytest.raises(MediaNotAttachableError, match="Instagram and TikTok"):
        check_media_required(["instagram", "twitter", "tiktok"], [])
    check_media_required(["twitter", "facebook"], [])
    check_media_required(["instagram"], [uuid4()])


def test_dedupe_ids_keeps_order() -> None:
    a, b = uuid4(), uuid4()
    assert dedupe_ids([b, a, b]) == [b, a]


def test_check_media_accepts_ready_assets_in_workspace() -> None:
    ws, a = uuid4(), uuid4()
    check_media(ws, [a], [PostableMedia(id=a, workspace_id=ws, is_ready=True)])


def test_check_media_treats_foreign_like_missing_and_flags_not_ready() -> None:
    ws, foreign, missing, pending = uuid4(), uuid4(), uuid4(), uuid4()
    found = [
        PostableMedia(id=foreign, workspace_id=uuid4(), is_ready=True),
        PostableMedia(id=pending, workspace_id=ws, is_ready=False),
    ]
    with pytest.raises(MediaNotAttachableError) as exc:
        check_media(ws, [foreign, missing, pending], found)
    detail = exc.value.detail
    assert f"not found in this workspace: {foreign}, {missing}" in detail
    assert f"still processing or failed to upload: {pending}" in detail


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("hello", 5),
        ("see https://example.com/a", 4 + 23),  # short URL counts 23
        ("x " + "https://e.co/" + "a" * 40, 2 + 53),  # long URL counts in full
        ("日本", 4),  # CJK counts 2
        ("🎉", 2),
    ],
)
def test_weighted_length_for_x(text: str, expected: int) -> None:
    assert weighted_length("twitter", text) == expected


def test_weighted_length_other_platforms_count_code_points() -> None:
    assert weighted_length("facebook", "日本 https://e.co") == len("日本 https://e.co")


def test_x_limit_uses_weighted_length() -> None:
    with pytest.raises(ContentTooLongError, match="X is 282"):
        build_platform_texts(["twitter"], "日" * 141, {})
    assert build_platform_texts(["twitter"], "日" * 140, {})["twitter"] == "日" * 140
