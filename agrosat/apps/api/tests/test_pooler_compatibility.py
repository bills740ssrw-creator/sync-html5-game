"""Connection-pooler compatibility: no server-side prepared statements.

Hosted transaction poolers (Supabase port 6543, pgbouncer) rotate the backend
session between statements, which breaks psycopg's auto-prepare after five
repeats ("prepared statement ... does not exist"). Both the SQLAlchemy engine
and the Huey queue must disable that auto-prepare.
"""

from __future__ import annotations

import pytest

from app.core.config import get_settings
from app.core.db import psycopg_connect_args
from app.core.queue import get_huey, reset_huey


def test_engine_connect_args_disable_prepared_statements() -> None:
    assert psycopg_connect_args() == {"prepare_threshold": None}


def test_huey_storage_disables_prepared_statements(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "AGROSAT_DATABASE_URL",
        "postgresql+psycopg://postgres:Strong%40Pass@pooler.example.test:6543/agrosat",
    )
    get_settings.cache_clear()
    reset_huey()
    try:
        storage = get_huey().storage
        assert storage.connection_params.get("prepare_threshold") is None
        assert "prepare_threshold" in storage.connection_params
    finally:
        reset_huey()
        get_settings.cache_clear()
