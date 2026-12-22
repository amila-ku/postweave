"""Shared FastAPI dependencies usable from any module's router.

The auth dependency lives here (not in modules/auth) so other modules can
import it without creating a cycle into auth's interface_adapters.
"""

from __future__ import annotations

from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.exceptions import AuthenticationError
from core.security import decode_token
from shared.dto import CurrentUser

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> CurrentUser:
    """Resolve the calling user from a Bearer access token.

    The active workspace comes only from the signed ``workspace_id`` claim,
    which login/refresh set after checking membership. There is deliberately
    no header override: an unsigned header would let any user act in another
    workspace. To switch workspace, call ``POST /auth/refresh`` with
    ``workspace_id``.

    Raises AuthenticationError on missing/invalid/expired tokens.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Missing bearer token")

    try:
        claims = decode_token(credentials.credentials)
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Access token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid access token") from exc

    if claims.get("type") != "access":
        raise AuthenticationError("Wrong token type — access token required")

    try:
        user_id = UUID(claims["sub"])
    except (KeyError, ValueError) as exc:
        raise AuthenticationError("Malformed token subject") from exc

    workspace_id_str = claims.get("workspace_id")
    workspace_id: UUID | None
    try:
        workspace_id = UUID(workspace_id_str) if workspace_id_str else None
    except ValueError as exc:
        raise AuthenticationError("Invalid workspace id") from exc

    return CurrentUser(
        user_id=user_id,
        email=claims.get("email", ""),
        workspace_id=workspace_id,
    )
