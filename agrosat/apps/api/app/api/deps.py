"""Shared FastAPI dependencies."""

from collections.abc import Callable, Iterator
from typing import Annotated, Literal

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.errors import RateLimitError, UnauthorizedError
from app.core.rate_limit import default_limiter
from app.db.models.user import User
from app.services.auth import AuthService
from app.services.pagination import clamp_limit, clamp_offset

bearer_scheme = HTTPBearer(auto_error=False)

Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]


def get_db() -> Iterator[Session]:
    """Yield a request-scoped database session.

    Transactions are the caller's responsibility (services commit explicitly);
    this dependency only guarantees the session is closed afterwards.
    """
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    credentials: Credentials,
    session: DbSession,
) -> User:
    """Return the user represented by the bearer token.

    Missing or structurally invalid credentials are rejected before the token is
    decoded. Cryptographically invalid and expired tokens are rejected by the
    authentication service, whose public error is deliberately generic.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Not authenticated")

    return AuthService(session).authenticate_token(credentials.credentials)


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_pagination(
    limit: Annotated[int | None, Query(ge=1, le=200)] = None,
    offset: Annotated[int | None, Query(ge=0)] = None,
) -> tuple[int, int]:
    """Return a validated and clamped ``(limit, offset)`` pagination pair."""
    return clamp_limit(limit), clamp_offset(offset)


Pagination = Annotated[tuple[int, int], Depends(get_pagination)]


def client_key(request: Request) -> str:
    """Best-effort client address for rate limiting.

    Behind a proxy (Vercel, nginx) the socket peer is the proxy, so every
    visitor would share one window. Prefer the edge-set ``x-real-ip`` header,
    then the first ``x-forwarded-for`` hop, then the socket peer for local dev.
    """
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


def rate_limit(scope: Literal["login", "register"]) -> Callable[[Request], None]:
    """Build a per-client fixed-window rate-limit dependency for `scope`.

    The limit is read from settings on every request so tests and operators can
    tune it without rebuilding the app; the counter itself lives in
    `app/core/rate_limit.py`.
    """

    def _dependency(request: Request) -> None:
        settings = get_settings()
        if scope == "login":
            limit = settings.auth_login_rate_limit_per_minute
        else:
            limit = settings.auth_register_rate_limit_per_minute
        client = client_key(request)
        if not default_limiter().hit(f"{scope}:{client}", limit=limit):
            raise RateLimitError("Too many attempts; please try again later.")

    return _dependency
