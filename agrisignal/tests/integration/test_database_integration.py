"""Integration tests against a live PostgreSQL + PostGIS instance.

Skipped (never failed) when no database is configured or reachable, so the
default `pytest` run works on a fresh clone without infrastructure.
"""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.core.config import get_settings

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def engine() -> Engine:
    settings = get_settings()
    if not settings.database_url:
        pytest.skip("AGRISIGNAL_DATABASE_URL is not configured")
    try:
        candidate = create_engine(settings.database_url)
        with candidate.connect():
            pass
    except Exception as exc:  # noqa: BLE001 - any connection problem = skip
        pytest.skip(f"database not reachable ({type(exc).__name__})")
    return candidate


def test_postgis_is_available(engine: Engine) -> None:
    with engine.connect() as connection:
        version = connection.execute(text("SELECT postgis_version()")).scalar_one()
    assert version


def test_core_schema_exists_after_migrations(engine: Engine) -> None:
    """Requires `alembic upgrade head` to have been applied to the database."""
    with engine.connect() as connection:
        exists = connection.execute(
            text(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name = 'crops'"
            )
        ).scalar()
    assert exists == 1, "crops table missing — run `alembic upgrade head` first"
