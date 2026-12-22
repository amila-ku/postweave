"""Workspace scoping for login, refresh and /auth/me.

Login and refresh sign a workspace the user belongs to into the access token
(requested one after a membership check, otherwise the user's oldest), and
``get_current_user`` reads the workspace only from that signed claim.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi.security import HTTPAuthorizationCredentials

from modules.auth.entities.exceptions import (
    InvalidCredentialsError,
    WorkspaceAccessDeniedError,
)
from modules.auth.entities.refresh_token import RefreshToken
from modules.auth.entities.user import User
from modules.auth.interface_adapters.workspace_bridge import WorkspaceAccessBridge
from modules.auth.use_cases._token_service import hash_refresh_token
from modules.auth.use_cases.get_me import GetMeInput, GetMeUseCase
from modules.auth.use_cases.login import LoginInput, LoginUseCase
from modules.auth.use_cases.ports import (
    PasswordHasherPort,
    RefreshTokenRepository,
    UserRepository,
    WorkspaceAccessPort,
)
from modules.auth.use_cases.refresh_tokens import RefreshTokensInput, RefreshTokensUseCase
from modules.workspaces.entities.workspace_member import WorkspaceMember
from modules.workspaces.use_cases.ports import WorkspaceMemberRepository
from shared.deps import get_current_user

CREATE_TOKEN = "modules.auth.use_cases._token_service.create_token"


def _user() -> User:
    return User(
        id=uuid4(),
        email="sam@example.com",
        password_hash="bcrypt::hash",
        full_name="Sam",
        created_at=datetime.now(UTC),
    )


def _hasher(verify: bool = True) -> MagicMock:
    hasher = MagicMock(spec=PasswordHasherPort)
    hasher.hash.return_value = "bcrypt::dummy"
    hasher.verify.return_value = verify
    return hasher


def _access(*, default: UUID | None = None, member_of: set[UUID] | None = None) -> AsyncMock:
    access = AsyncMock(spec=WorkspaceAccessPort)
    access.default_workspace_id.return_value = default
    members = member_of or set()
    access.is_member.side_effect = lambda _user_id, ws: ws in members
    return access


def _login(user: User | None, access: AsyncMock, hasher: MagicMock | None = None):
    user_repo = AsyncMock(spec=UserRepository)
    user_repo.get_by_email.return_value = user
    refresh_repo = AsyncMock(spec=RefreshTokenRepository)
    use_case = LoginUseCase(
        user_repo=user_repo,
        refresh_token_repo=refresh_repo,
        password_hasher=hasher or _hasher(),
        workspace_access=access,
    )
    return use_case, refresh_repo


# ---- Login ------------------------------------------------------------------


@pytest.mark.unit
async def test_login_signs_default_workspace_into_token() -> None:
    """Without a requested workspace, the user's default one is used."""
    user, ws = _user(), uuid4()
    use_case, _ = _login(user, _access(default=ws))

    with patch(CREATE_TOKEN, return_value="jwt") as create:
        output = await use_case.execute(LoginInput(email=user.email, password="pw"))

    assert output.workspace_id == ws
    assert create.call_args.kwargs["workspace_id"] == str(ws)


@pytest.mark.unit
async def test_login_uses_requested_workspace_when_member() -> None:
    """A requested workspace the user belongs to wins over the default."""
    user, default, other = _user(), uuid4(), uuid4()
    use_case, _ = _login(user, _access(default=default, member_of={default, other}))

    with patch(CREATE_TOKEN, return_value="jwt") as create:
        output = await use_case.execute(
            LoginInput(email=user.email, password="pw", workspace_id=other)
        )

    assert output.workspace_id == other
    assert create.call_args.kwargs["workspace_id"] == str(other)


@pytest.mark.unit
async def test_login_rejects_workspace_user_is_not_member_of() -> None:
    """Asking for someone else's workspace is refused and no tokens are issued."""
    user = _user()
    use_case, refresh_repo = _login(user, _access(default=uuid4()))

    with pytest.raises(WorkspaceAccessDeniedError):
        await use_case.execute(LoginInput(email=user.email, password="pw", workspace_id=uuid4()))
    refresh_repo.save.assert_not_awaited()


@pytest.mark.unit
async def test_login_without_any_workspace_issues_unscoped_token() -> None:
    """A user with no workspaces can still log in; the token has no workspace."""
    user = _user()
    use_case, _ = _login(user, _access(default=None))

    with patch(CREATE_TOKEN, return_value="jwt") as create:
        output = await use_case.execute(LoginInput(email=user.email, password="pw"))

    assert output.workspace_id is None
    assert create.call_args.kwargs["workspace_id"] is None


@pytest.mark.unit
async def test_login_unknown_email_still_runs_a_password_check() -> None:
    """Unknown emails spend bcrypt time too, so timing doesn't reveal accounts."""
    hasher = _hasher()
    access = _access()
    use_case, _ = _login(None, access, hasher)

    with pytest.raises(InvalidCredentialsError):
        await use_case.execute(LoginInput(email="ghost@example.com", password="pw"))

    hasher.verify.assert_called_once()
    access.default_workspace_id.assert_not_awaited()


@pytest.mark.unit
async def test_login_bad_password_does_not_look_up_workspaces() -> None:
    """Workspace membership is only consulted after the password checks out."""
    user = _user()
    access = _access(default=uuid4())
    use_case, _ = _login(user, access, _hasher(verify=False))

    with pytest.raises(InvalidCredentialsError):
        await use_case.execute(LoginInput(email=user.email, password="nope"))
    access.default_workspace_id.assert_not_awaited()
    access.is_member.assert_not_awaited()


# ---- Refresh ----------------------------------------------------------------


def _refresh(user: User, access: AsyncMock, raw: str = "raw"):
    record = RefreshToken(
        id=uuid4(),
        user_id=user.id,
        token_hash=hash_refresh_token(raw),
        expires_at=datetime.now(UTC) + timedelta(days=1),
        revoked_at=None,
        created_at=datetime.now(UTC),
    )
    refresh_repo = AsyncMock(spec=RefreshTokenRepository)
    refresh_repo.find_by_hash.return_value = record
    user_repo = AsyncMock(spec=UserRepository)
    user_repo.get_by_id.return_value = user
    use_case = RefreshTokensUseCase(
        refresh_token_repo=refresh_repo, user_repo=user_repo, workspace_access=access
    )
    return use_case, refresh_repo


@pytest.mark.unit
async def test_refresh_keeps_default_workspace() -> None:
    """Rotating tokens no longer drops the workspace from the access token."""
    user, ws = _user(), uuid4()
    use_case, _ = _refresh(user, _access(default=ws))

    with patch(CREATE_TOKEN, return_value="jwt") as create:
        output = await use_case.execute(RefreshTokensInput(refresh_token="raw"))

    assert output.workspace_id == ws
    assert create.call_args.kwargs["workspace_id"] == str(ws)


@pytest.mark.unit
async def test_refresh_switches_to_requested_member_workspace() -> None:
    """Refresh with workspace_id is how a user switches workspace."""
    user, default, other = _user(), uuid4(), uuid4()
    use_case, _ = _refresh(user, _access(default=default, member_of={default, other}))

    with patch(CREATE_TOKEN, return_value="jwt"):
        output = await use_case.execute(RefreshTokensInput(refresh_token="raw", workspace_id=other))

    assert output.workspace_id == other


@pytest.mark.unit
async def test_refresh_denied_workspace_leaves_refresh_token_valid() -> None:
    """A refused switch fails before rotation, so the client's token still works."""
    user = _user()
    use_case, refresh_repo = _refresh(user, _access(default=uuid4()))

    with pytest.raises(WorkspaceAccessDeniedError):
        await use_case.execute(RefreshTokensInput(refresh_token="raw", workspace_id=uuid4()))
    refresh_repo.revoke.assert_not_awaited()
    refresh_repo.save.assert_not_awaited()


# ---- /auth/me ---------------------------------------------------------------


@pytest.mark.unit
async def test_get_me_returns_default_workspace() -> None:
    """/auth/me exposes default_workspace_id, which the frontend reads."""
    user, ws = _user(), uuid4()
    user_repo = AsyncMock(spec=UserRepository)
    user_repo.get_by_id.return_value = user

    output = await GetMeUseCase(user_repo, _access(default=ws)).execute(GetMeInput(user_id=user.id))

    assert output.user is user
    assert output.default_workspace_id == ws


# ---- Bridge -----------------------------------------------------------------


def _member(user_id: UUID, ws: UUID) -> WorkspaceMember:
    return WorkspaceMember(
        id=uuid4(), workspace_id=ws, user_id=user_id, role="OWNER", created_at=datetime.now(UTC)
    )


@pytest.mark.unit
async def test_bridge_default_is_oldest_active_membership() -> None:
    """The repo returns active memberships oldest first; the bridge takes the first."""
    user_id, first, second = uuid4(), uuid4(), uuid4()
    repo = AsyncMock(spec=WorkspaceMemberRepository)
    repo.list_active_by_user.return_value = [_member(user_id, first), _member(user_id, second)]
    bridge = WorkspaceAccessBridge(repo)

    assert await bridge.default_workspace_id(user_id) == first
    assert await bridge.is_member(user_id, second) is True
    assert await bridge.is_member(user_id, uuid4()) is False


@pytest.mark.unit
async def test_bridge_handles_user_without_workspaces() -> None:
    """No memberships means no default and no access."""
    repo = AsyncMock(spec=WorkspaceMemberRepository)
    repo.list_active_by_user.return_value = []
    bridge = WorkspaceAccessBridge(repo)

    assert await bridge.default_workspace_id(uuid4()) is None
    assert await bridge.is_member(uuid4(), uuid4()) is False


# ---- get_current_user -------------------------------------------------------


@pytest.mark.unit
async def test_current_user_workspace_comes_only_from_signed_claim() -> None:
    """There is no unsigned header override; the workspace is the token's claim."""
    user_id, ws = uuid4(), uuid4()
    claims = {"sub": str(user_id), "type": "access", "workspace_id": str(ws), "email": "s@x.io"}

    with patch("shared.deps.decode_token", return_value=claims):
        current = await get_current_user(
            HTTPAuthorizationCredentials(scheme="Bearer", credentials="signed.jwt")
        )

    assert current.user_id == user_id
    assert current.workspace_id == ws


@pytest.mark.unit
def test_current_user_has_no_workspace_header_parameter() -> None:
    """Guard against re-adding an X-Workspace-Id override without a membership check."""
    import inspect

    assert list(inspect.signature(get_current_user).parameters) == ["credentials"]
