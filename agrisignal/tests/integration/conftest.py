"""Shared fixtures for the database integration tests.

Every test in this package needs a real PostgreSQL + PostGIS instance. When no
database is configured or reachable the tests **skip** — they never fail —
so the default `pytest` run works on a fresh clone without infrastructure.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from app.core.config import get_settings


@pytest.fixture(scope="session")
def engine() -> Engine:
    """Return a connected engine, or skip when no database is available."""
    settings = get_settings()
    if not settings.database_url:
        pytest.skip("AGRISIGNAL_DATABASE_URL is not configured")
    try:
        candidate = create_engine(settings.database_url)
        with candidate.connect():
            pass
    except Exception as exc:  # noqa: BLE001 - any connection problem means skip
        pytest.skip(f"database not reachable ({type(exc).__name__})")
    return candidate
