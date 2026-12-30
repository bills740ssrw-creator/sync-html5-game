"""Huey task queue wired to PostgreSQL (ADR-0010).

The queue lives in the same PostgreSQL instance as the application data: no
broker service, no second database driver (Huey's `postgres` extra requires
psycopg 3, which is already a dependency).

Two properties matter for the rest of the code base:

* the Huey instance is created **lazily** and does **not** open a connection
  while it is being constructed — importing the API or the worker modules
  never touches the database;
* the queue tables are created explicitly (`ensure_queue_ready`) by the worker
  at start-up and by the API before its first enqueue, using the idempotent
  `create table if not exists` DDL that ships with Huey.
"""

from __future__ import annotations

from functools import lru_cache

from huey import Huey
from huey.storage import PostgresStorage

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

QUEUE_NAME = "agrosat"
TABLE_PREFIX = "huey"


def to_psycopg_dsn(database_url: str) -> str:
    """Convert a SQLAlchemy URL into a libpq-style DSN understood by psycopg.

    SQLAlchemy URLs carry the driver in the scheme (``postgresql+psycopg://``);
    psycopg expects ``postgresql://``. Any other scheme is passed through
    unchanged so the caller gets psycopg's own error message.
    """
    if "://" not in database_url:
        return database_url
    scheme, _, remainder = database_url.partition("://")
    if "+" in scheme:
        scheme = scheme.split("+", 1)[0]
    return f"{scheme}://{remainder}"


@lru_cache(maxsize=1)
def get_huey() -> Huey:
    """Return the process-wide Huey instance backed by PostgreSQL.

    Constructing the instance does not connect to the database; the storage
    connects when the queue is first used.
    """
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError(
            "AGROSAT_DATABASE_URL is not configured; the task queue needs "
            "PostgreSQL storage (see docs/adr/0010-task-queue-huey.md)."
        )
    dsn = to_psycopg_dsn(settings.database_url)
    logger.info(
        "queue.initialised",
        queue=QUEUE_NAME,
        storage="postgres",
        table_prefix=TABLE_PREFIX,
    )
    return Huey(
        name=QUEUE_NAME,
        results=True,
        utc=True,
        immediate=False,
        storage_class=PostgresStorage,
        dsn=dsn,
        table_prefix=TABLE_PREFIX,
        create_tables=False,
        # Poolers in transaction mode (Supabase port 6543) cannot keep
        # psycopg's automatic server-side prepared statements; disable them.
        prepare_threshold=None,
    )


def ensure_queue_ready(huey: Huey | None = None) -> None:
    """Create the queue tables if they do not exist yet.

    The DDL is idempotent, so this is safe to call on every start-up and
    before every enqueue.
    """
    instance = huey or get_huey()
    storage = instance.storage
    initialize = getattr(storage, "initialize_schema", None)
    if initialize is None:  # pragma: no cover - non-SQL storage
        return
    initialize()
    logger.info("queue.ready", queue=QUEUE_NAME)


def reset_huey() -> None:
    """Drop the cached Huey instance (used by tests)."""
    get_huey.cache_clear()
