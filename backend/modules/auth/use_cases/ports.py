"""Abstract output ports for the auth module — Layer 2.

Concrete implementations live in ``interface_adapters/`` (repository
adapters) and ``frameworks/`` (cross-module bridges). Use cases depend on
the ABCs declared here so Layer 2 stays free of SQLAlchemy / FastAPI / other
module imports.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ..entities.refresh_token import RefreshToken
from ..entities.user import User

# ---- Persistence ports ------------------------------------------------------


class UserRepository(ABC):
    """Persistence port for :class:`User` aggregates."""

    @abstractmethod
    async def get_by_id(self, user_id: UUID) -> User | None:
        """Return the active user by id, or ``None`` if missing/deleted."""

    @abstractmethod
    async def get_by_email(self, email: str) -> User | None:
        """Return the active user by email (lower-cased), or ``None``."""

    @abstractmethod
    async def save(self, user: User) -> None:
        """Insert or update the user row."""


class RefreshTokenRepository(ABC):
    """Persistence port for :class:`RefreshToken` rows."""

    @abstractmethod
    async def save(self, refresh_token: RefreshToken) -> None:
        """Insert or update a refresh-token row."""

    @abstractmethod
    async def find_by_hash(self, token_hash: str) -> RefreshToken | None:
        """Look up a refresh token by sha256 hex digest."""

    @abstractmethod
    async def revoke(self, refresh_token: RefreshToken) -> None:
        """Mark a specific refresh token revoked."""

    @abstractmethod
    async def revoke_all_for_user(self, user_id: UUID) -> None:
        """Revoke every active refresh token belonging to the user."""


# ---- Crypto / service ports -------------------------------------------------


class PasswordHasherPort(ABC):
    """Indirection over bcrypt password hashing.

    Defined here so use-case unit tests can mock hashing — avoiding the
    multi-hundred-millisecond bcrypt cost on every test run.
    """

    @abstractmethod
    def hash(self, plaintext: str) -> str:
        """Return a bcrypt hash for the plaintext password."""

    @abstractmethod
    def verify(self, plaintext: str, hashed: str) -> bool:
        """Return ``True`` if ``plaintext`` matches ``hashed``."""


# ---- Cross-module ports -----------------------------------------------------


@dataclass
class WorkspaceCreationRequest:
    """DTO passed across the auth → workspaces boundary."""

    name: str
    owner_id: UUID
    default_timezone: str = "UTC"


@dataclass
class WorkspaceCreationResult:
    """Result returned by :class:`WorkspaceCreationPort`."""

    workspace_id: UUID
    name: str
    slug: str


class WorkspaceCreationPort(ABC):
    """Output port the SignUp use case uses to seed a default workspace.

    The concrete implementation (``interface_adapters/workspace_bridge.py``)
    forwards to the workspaces module's ``CreateWorkspaceUseCase`` — keeping
    the dependency edge a runtime composition rather than a layer violation.
    """

    @abstractmethod
    async def create_default_workspace(
        self, request: WorkspaceCreationRequest
    ) -> WorkspaceCreationResult:
        """Create the user's initial workspace and return its identity."""


class WorkspaceAccessPort(ABC):
    """Output port for the workspace memberships login/refresh need.

    Implemented by ``interface_adapters/workspace_bridge.py`` on top of the
    workspaces module, so Layer 2 never imports across modules. Only
    memberships in non-deleted workspaces count.
    """

    @abstractmethod
    async def default_workspace_id(self, user_id: UUID) -> UUID | None:
        """Return the user's default (oldest) workspace, or ``None`` if they have none."""

    @abstractmethod
    async def is_member(self, user_id: UUID, workspace_id: UUID) -> bool:
        """Return ``True`` if the user belongs to the (non-deleted) workspace."""


# ---- Token DTOs (shared between use cases) ----------------------------------


@dataclass
class IssuedTokens:
    """Pair of access + refresh tokens emitted by login/refresh/sign-up."""

    access_token: str
    refresh_token: str
    refresh_token_expires_at: datetime
