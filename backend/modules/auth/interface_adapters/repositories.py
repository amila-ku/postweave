"""SQLAlchemy repository adapters for the auth module — Layer 3.

Implements :class:`UserRepository` and :class:`RefreshTokenRepository` from
``use_cases/ports.py`` against the ORM models in ``frameworks/orm_models.py``.
ORM rows never cross the Layer 3/2 boundary — entities are returned instead.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..entities.refresh_token import RefreshToken
from ..entities.user import User
from ..frameworks.orm_models import RefreshTokenORM, UserORM
from ..use_cases.ports import RefreshTokenRepository, UserRepository


class SQLAlchemyUserRepository(UserRepository):
    """Persistence adapter for :class:`User` aggregates."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind the adapter to an async SQLAlchemy session."""
        self._session = session

    async def get_by_id(self, user_id: UUID) -> User | None:
        """Return the active user by id (filters ``deleted_at IS NULL``)."""
        stmt = select(UserORM).where(UserORM.id == user_id, UserORM.deleted_at.is_(None))
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return self._to_entity(row) if row else None

    async def get_by_email(self, email: str) -> User | None:
        """Return the active user by case-folded email or ``None``."""
        stmt = select(UserORM).where(UserORM.email == email.lower(), UserORM.deleted_at.is_(None))
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return self._to_entity(row) if row else None

    async def save(self, user: User) -> None:
        """Insert or update the user row via SQLAlchemy ``merge``."""
        orm = self._to_orm(user)
        await self._session.merge(orm)
        await self._session.flush()

    # ---- Mapping ------------------------------------------------------------

    @staticmethod
    def _to_entity(orm: UserORM) -> User:
        """Map an ORM row to the domain entity."""
        return User(
            id=orm.id,
            email=orm.email,
            password_hash=orm.password_hash,
            full_name=orm.full_name,
            email_verified_at=orm.email_verified_at,
            created_at=orm.created_at,
            deleted_at=orm.deleted_at,
        )

    @staticmethod
    def _to_orm(entity: User) -> UserORM:
        """Map a domain entity to an ORM row suitable for ``merge``."""
        return UserORM(
            id=entity.id,
            email=entity.email,
            password_hash=entity.password_hash,
            full_name=entity.full_name,
            email_verified_at=entity.email_verified_at,
            deleted_at=entity.deleted_at,
        )


class SQLAlchemyRefreshTokenRepository(RefreshTokenRepository):
    """Persistence adapter for :class:`RefreshToken` rows.

    Refresh tokens are stored as their sha256 hex digest (ADR-003). Callers
    must hash the raw token before invoking ``find_by_hash``/``save`` — this
    adapter persists exactly the bytes it is handed.
    """

    def __init__(self, session: AsyncSession) -> None:
        """Bind the adapter to an async SQLAlchemy session."""
        self._session = session

    async def save(self, refresh_token: RefreshToken) -> None:
        """Insert or update a refresh-token row via ``merge``."""
        orm = RefreshTokenORM(
            id=refresh_token.id,
            user_id=refresh_token.user_id,
            token_hash=refresh_token.token_hash,
            expires_at=refresh_token.expires_at,
            revoked_at=refresh_token.revoked_at,
        )
        await self._session.merge(orm)
        await self._session.flush()

    async def find_by_hash(self, token_hash: str) -> RefreshToken | None:
        """Return the refresh-token row with this sha256 digest, or ``None``."""
        stmt = select(RefreshTokenORM).where(RefreshTokenORM.token_hash == token_hash)
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return self._to_entity(row) if row else None

    async def revoke(self, refresh_token: RefreshToken) -> None:
        """Mark a specific refresh token revoked (idempotent)."""
        now = datetime.now(UTC)
        refresh_token.revoke(now=now)
        stmt = (
            update(RefreshTokenORM)
            .where(RefreshTokenORM.id == refresh_token.id)
            .values(revoked_at=refresh_token.revoked_at)
        )
        await self._session.execute(stmt)
        await self._session.flush()

    async def revoke_all_for_user(self, user_id: UUID) -> None:
        """Revoke every active refresh token belonging to ``user_id``."""
        now = datetime.now(UTC)
        stmt = (
            update(RefreshTokenORM)
            .where(
                RefreshTokenORM.user_id == user_id,
                RefreshTokenORM.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await self._session.execute(stmt)
        await self._session.flush()

    # ---- Mapping ------------------------------------------------------------

    @staticmethod
    def _to_entity(orm: RefreshTokenORM) -> RefreshToken:
        """Map a refresh-token ORM row to the domain entity."""
        return RefreshToken(
            id=orm.id,
            user_id=orm.user_id,
            token_hash=orm.token_hash,
            expires_at=orm.expires_at,
            revoked_at=orm.revoked_at,
            created_at=orm.created_at,
        )
