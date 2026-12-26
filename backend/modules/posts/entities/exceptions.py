"""Domain exceptions for the posts module — Layer 1.

Subclasses of ``core.exceptions.DomainError`` so the global FastAPI handler
in ``main.py`` renders them as RFC 9457 ProblemDetail responses.
"""

from __future__ import annotations

from core.exceptions import ConflictError, NotFoundError, ValidationError


class PostNotFoundError(NotFoundError):
    """Raised when a post lookup fails or the row is soft-deleted."""

    error_type = "https://postweave.dev/errors/post-not-found"
    title = "Post not found"


class PostNotDraftError(ConflictError):
    """Raised when a transition is attempted from a non-DRAFT state.

    Most edits (update, schedule) require the post to be a DRAFT.
    """

    error_type = "https://postweave.dev/errors/post-not-draft"
    title = "Post is not a draft"


class PostNotScheduledError(ConflictError):
    """Raised when unschedule is attempted on a post that is not SCHEDULED."""

    error_type = "https://postweave.dev/errors/post-not-scheduled"
    title = "Post is not scheduled"


class ScheduledTimeInPastError(ValidationError):
    """Raised when a post is scheduled with a UTC time at or before ``now``."""

    error_type = "https://postweave.dev/errors/scheduled-time-in-past"
    title = "Scheduled time must be in the future"


class NoChannelsSelectedError(ValidationError):
    """Raised when scheduling a post without selecting any target channels."""

    error_type = "https://postweave.dev/errors/no-channels-selected"
    title = "At least one target channel is required"


class EmptyContentError(ValidationError):
    """Raised when a post has no content for any selected platform."""

    error_type = "https://postweave.dev/errors/empty-content"
    title = "Post content cannot be empty"


class ReservedContentKeyError(ValidationError):
    """Raised when client-sent content uses a key reserved for internal state."""

    error_type = "https://postweave.dev/errors/reserved-content-key"
    title = "Content key is reserved"


class UnsupportedPlatformError(ValidationError):
    """Raised when a post targets a platform the product does not support."""

    error_type = "https://postweave.dev/errors/unsupported-platform"
    title = "Unsupported platform"


class ContentTooLongError(ValidationError):
    """Raised when a platform's text exceeds that platform's character limit."""

    error_type = "https://postweave.dev/errors/content-too-long"
    title = "Post text is too long for a platform"


class ChannelResolutionError(ValidationError):
    """Raised when requested platforms or accounts can't be mapped to channels.

    ``detail`` lists every problem (no account, account needs reconnecting,
    more than one account to choose from, unknown account id). It is written
    to be shown to the user as-is.
    """

    error_type = "https://postweave.dev/errors/channel-resolution"
    title = "Could not choose the accounts to post to"


class MediaNotAttachableError(ValidationError):
    """Raised when media can't be attached: missing, foreign, not ready, or required."""

    error_type = "https://postweave.dev/errors/media-not-attachable"
    title = "Media cannot be attached"


class DuplicateRequestInProgressError(ConflictError):
    """Raised when an identical create-and-schedule request is still running."""

    error_type = "https://postweave.dev/errors/duplicate-request-in-progress"
    title = "This post is already being scheduled"
