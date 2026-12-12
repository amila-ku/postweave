"""Unit tests for :class:`InitOAuthUseCase`.

Pure-Python tests — all ports mocked with :class:`AsyncMock`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from modules.channels.shared.entities.oauth_state import OAuthState
from modules.channels.shared.use_cases.init_oauth import (
    OAUTH_STATE_TTL_MINUTES,
    InitOAuthInput,
    InitOAuthUseCase,
)


@pytest.mark.asyncio
async def test_init_oauth_for_twitter_generates_pkce_and_persists_state() -> None:
    """Twitter platform must produce a PKCE verifier and an authorize URL."""
    state_repo = AsyncMock()
    state_repo.save = AsyncMock()

    oauth_port = MagicMock()
    oauth_port.build_authorize_url = AsyncMock(return_value="https://example/auth?state=abc")

    use_case = InitOAuthUseCase(state_repo=state_repo, oauth_port=oauth_port)
    user_id = uuid4()
    workspace_id = uuid4()

    output = await use_case.execute(
        InitOAuthInput(user_id=user_id, workspace_id=workspace_id, platform="twitter")
    )

    assert output.authorize_url == "https://example/auth?state=abc"
    assert isinstance(output.state, str) and len(output.state) >= 16
    assert output.expires_at > datetime.now(UTC)
    # PKCE -> code_verifier must be passed to the gateway.
    call_kwargs = oauth_port.build_authorize_url.call_args.kwargs
    assert call_kwargs["state"] == output.state
    assert call_kwargs["code_verifier"] is not None
    assert call_kwargs["tenant_id"] == str(workspace_id)
    state_repo.save.assert_awaited_once()
    persisted: OAuthState = state_repo.save.await_args.args[0]
    assert persisted.platform == "twitter"
    assert persisted.code_verifier is not None
    assert persisted.workspace_id == workspace_id
    assert persisted.user_id == user_id


@pytest.mark.asyncio
async def test_init_oauth_for_instagram_skips_pkce() -> None:
    """Instagram does not use PKCE — verifier must remain ``None``."""
    state_repo = AsyncMock()
    oauth_port = MagicMock()
    oauth_port.build_authorize_url = AsyncMock(return_value="https://example/ig")

    use_case = InitOAuthUseCase(state_repo=state_repo, oauth_port=oauth_port)
    await use_case.execute(
        InitOAuthInput(user_id=uuid4(), workspace_id=uuid4(), platform="instagram")
    )

    call_kwargs = oauth_port.build_authorize_url.call_args.kwargs
    assert call_kwargs["code_verifier"] is None
    persisted: OAuthState = state_repo.save.await_args.args[0]
    assert persisted.code_verifier is None


@pytest.mark.asyncio
async def test_init_oauth_state_ttl_matches_constant() -> None:
    """Persisted ``expires_at`` is approximately TTL minutes in the future."""
    state_repo = AsyncMock()
    oauth_port = MagicMock()
    oauth_port.build_authorize_url = AsyncMock(return_value="https://example/fb")

    use_case = InitOAuthUseCase(state_repo=state_repo, oauth_port=oauth_port)
    before = datetime.now(UTC)
    output = await use_case.execute(
        InitOAuthInput(user_id=uuid4(), workspace_id=uuid4(), platform="facebook")
    )

    expected = before + timedelta(minutes=OAUTH_STATE_TTL_MINUTES)
    # Allow a 5-second slop window.
    assert abs((output.expires_at - expected).total_seconds()) < 5


@pytest.mark.asyncio
async def test_init_oauth_generates_unique_state_per_call() -> None:
    """Two consecutive calls must mint different state values (randomness)."""
    state_repo = AsyncMock()
    oauth_port = MagicMock()
    oauth_port.build_authorize_url = AsyncMock(return_value="https://example/x")

    use_case = InitOAuthUseCase(state_repo=state_repo, oauth_port=oauth_port)
    inp = InitOAuthInput(user_id=uuid4(), workspace_id=uuid4(), platform="twitter")

    out1 = await use_case.execute(inp)
    out2 = await use_case.execute(inp)
    assert out1.state != out2.state
