"""Shared FastAPI dependencies."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.db import get_session_factory
from app.core.errors import UnauthorizedError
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
