"""Database engine and session management (SQLAlchemy 2.x, psycopg 3).

The engine is created lazily: importing the application — or running the test
suite without a database — never opens a connection. All access goes through
SQLAlchemy sessions; raw SQL must always be parameterised.
"""

import threading

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
# FastAPI runs sync endpoints in a threadpool; the first concurrent requests
# must not race engine creation (audit finding M5). RLock because
# get_session_factory() calls get_engine() while holding the lock.
_engine_lock = threading.RLock()


def psycopg_connect_args() -> dict[str, object]:
    """Extra psycopg options passed to every engine connection.

    Hosted connection poolers in transaction mode (Supabase's port 6543,
    pgbouncer) hand each statement a different backend session, so psycopg's
    automatic server-side prepared statements (after five repeats) can
    reference a statement that no longer exists. Disabling the auto-prepare
    keeps the driver safe behind any pooler.
    """
    return {"prepare_threshold": None}


def get_engine() -> Engine:
    """Return the process-wide engine, creating it on first use.

    Raises a descriptive RuntimeError when no database URL is configured, so
    misconfiguration is obvious instead of surfacing as a driver error.
    """
    global _engine, _session_factory
    with _engine_lock:
        if _engine is None:
            settings = get_settings()
            if not settings.database_url:
                raise RuntimeError(
                    "AGROSAT_DATABASE_URL is not configured. "
                    "Copy .env.example to .env and set it (see docs/ARCHITECTURE.md)."
                )
            _engine = create_engine(
                settings.database_url,
                echo=settings.db_echo,
                pool_pre_ping=True,
                pool_size=settings.db_pool_size,
                max_overflow=settings.db_max_overflow,
                connect_args=psycopg_connect_args(),
            )
            _session_factory = sessionmaker(
                bind=_engine,
                expire_on_commit=False,
                autoflush=False,
            )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the session factory bound to the lazily created engine."""
    with _engine_lock:
        if _session_factory is None:
            get_engine()
    assert _session_factory is not None, "session factory must exist after engine creation"
    return _session_factory


def dispose_engine() -> None:
    """Dispose the engine (used on shutdown and between test runs)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
