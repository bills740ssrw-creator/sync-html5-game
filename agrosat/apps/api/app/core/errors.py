"""Service-layer error types.

The API layer maps these onto HTTP status codes in one place
(`app/api/error_handlers.py`), so services never import FastAPI.
"""

from __future__ import annotations


class ServiceError(Exception):
    """Base class for expected, client-visible failures."""

    status_code: int = 400
    code: str = "service_error"

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(ServiceError):
    """The request was understood but is not valid."""

    status_code = 422
    code = "validation_error"


class UnauthorizedError(ServiceError):
    """The caller could not be authenticated."""

    status_code = 401
    code = "unauthorized"


class ForbiddenError(ServiceError):
    """The caller is authenticated but not allowed to touch this resource."""

    status_code = 403
    code = "forbidden"


class NotFoundError(ServiceError):
    """The resource does not exist (or is not visible to the caller)."""

    status_code = 404
    code = "not_found"


class ConflictError(ServiceError):
    """The request conflicts with the current state of the resource."""

    status_code = 409
    code = "conflict"


class RateLimitError(ServiceError):
    """The caller sent too many requests in a short window."""

    status_code = 429
    code = "rate_limited"
