"""Shared FastAPI dependencies."""

from collections.abc import Iterator

from sqlalchemy.orm import Session

from app.core.db import get_session_factory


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
