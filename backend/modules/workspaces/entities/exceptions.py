"""Workspace domain exceptions — Layer 1.

Subclass ``core.exceptions.DomainError`` so the global FastAPI handler
renders them as RFC 9457 ProblemDetail responses.
"""

from __future__ import annotations

from core.exceptions import AuthorizationError, ConflictError, NotFoundError, ValidationError


class WorkspaceNotFoundError(NotFoundError):
    """Raised when a workspace lookup fails."""

    error_type = "https://postweave.dev/errors/workspace-not-found"
    title = "Workspace not found"


class NotAWorkspaceMemberError(AuthorizationError):
    """Raised when the caller lacks membership / required role in a workspace."""

    error_type = "https://postweave.dev/errors/not-a-workspace-member"
    title = "Not a workspace member"


class SlugAlreadyExistsError(ConflictError):
    """Raised when a workspace slug collides with an existing row."""

    error_type = "https://postweave.dev/errors/workspace-slug-conflict"
    title = "Workspace slug already exists"


class OnlyOwnerCanDeleteError(AuthorizationError):
    """Raised when a non-owner member tries to delete a workspace.

    Distinct from :class:`NotAWorkspaceMemberError` (which fires when the
    caller is not a member at all) — separate type lets callers and audit
    logs distinguish "not a member" from "wrong role". The current
    ``DeleteWorkspaceUseCase`` collapses both signals into
    :class:`NotAWorkspaceMemberError` for response simplicity; this
    exception is available for finer-grained checks in future flows
    (transfer-ownership, billing, etc.).
    """

    error_type = "https://postweave.dev/errors/only-owner-can-delete"
    title = "Only the workspace owner can delete it"


class OnlyOwnerCanUpdateError(AuthorizationError):
    """Raised when a non-owner member tries to change workspace settings."""

    error_type = "https://postweave.dev/errors/only-owner-can-update"
    title = "Only the workspace owner can change its settings"


class InvalidWorkspaceSettingsError(ValidationError):
    """Raised for an empty/too-long name or an unknown IANA timezone."""

    error_type = "https://postweave.dev/errors/invalid-workspace-settings"
    title = "Invalid workspace settings"
