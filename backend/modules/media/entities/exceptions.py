"""Domain exceptions for the media module — Layer 1.

Subclasses of ``core.exceptions.DomainError`` so the global FastAPI handler
in ``main.py`` renders them as RFC 9457 ProblemDetail responses.
"""

from __future__ import annotations

from core.exceptions import NotFoundError, ValidationError


class MediaNotFoundError(NotFoundError):
    """Raised when a media asset lookup fails or the row is soft-deleted."""

    error_type = "https://postweave.dev/errors/media-not-found"
    title = "Media asset not found"


class UnsupportedMimeTypeError(ValidationError):
    """Raised when the upload request specifies an unsupported MIME type."""

    error_type = "https://postweave.dev/errors/media-unsupported-mime"
    title = "Unsupported media MIME type"


class MediaTooLargeError(ValidationError):
    """Raised when the upload request exceeds the platform size limit (ADR-004)."""

    error_type = "https://postweave.dev/errors/media-too-large"
    title = "Media file exceeds maximum allowed size"


class MediaUploadIncompleteError(ValidationError):
    """Raised on confirm when the object is not present in R2."""

    error_type = "https://postweave.dev/errors/media-upload-incomplete"
    title = "Media upload not found in object storage"
