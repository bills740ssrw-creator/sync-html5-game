"""The Alembic migration must describe exactly the ORM schema.

The migration is hand-written (autogenerate needs a live database), so this
test renders it offline and compares it with the SQLAlchemy metadata. It
catches a column that exists in only one of the two places, and a constraint
that was renamed on one side only.

No database is required: ``alembic upgrade head --sql`` emits the DDL
without connecting.
"""

from __future__ import annotations

import contextlib
import io
import re
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from app.core.config import get_settings
from app.db import models  # noqa: F401 - imported for metadata side effects
from app.db.base import Base

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"

_CREATE_TABLE = re.compile(r"CREATE TABLE (?P<name>\w+) \((?P<body>.*?)\n\);", re.DOTALL)
_COLUMN = re.compile(r"^\s{4}(?P<name>\w+)\s", re.MULTILINE)


@pytest.fixture(scope="module")
def migration_sql() -> str:
    """Render the whole migration chain as offline SQL."""
    config = Config(str(ALEMBIC_INI))
    # The ini file uses a relative script_location; make it absolute so the
    # test does not depend on the working directory.
    config.set_main_option("script_location", str(ALEMBIC_INI.parent / "migrations"))
    config.set_main_option(
        "sqlalchemy.url", "postgresql+psycopg://agrosat:agrosat@localhost:5432/agrosat"
    )
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        command.upgrade(config, "head", sql=True)
    return buffer.getvalue()


def _tables_in_sql(sql: str) -> dict[str, set[str]]:
    """Return the column names of every table in the rendered SQL."""
    tables: dict[str, set[str]] = {}
    for match in _CREATE_TABLE.finditer(sql):
        columns = {
            column.group("name")
            for column in _COLUMN.finditer(match.group("body"))
            if column.group("name").upper()
            not in {"CONSTRAINT", "FOREIGN", "PRIMARY", "UNIQUE", "CHECK"}
        }
        tables[match.group("name")] = columns
    return tables


def test_migration_creates_every_orm_table(migration_sql: str) -> None:
    """Every table in the metadata is created by the migration."""
    sql_tables = _tables_in_sql(migration_sql)
    orm_tables = set(Base.metadata.tables)

    assert "users" in sql_tables
    assert orm_tables - set(sql_tables) == set()


def test_migration_columns_match_the_orm(migration_sql: str) -> None:
    """Every table has exactly the columns declared by the ORM."""
    sql_tables = _tables_in_sql(migration_sql)

    mismatches: list[str] = []
    for name, table in Base.metadata.tables.items():
        if name not in sql_tables:
            continue
        orm_columns = {column.name for column in table.columns}
        sql_columns = sql_tables[name]
        missing = orm_columns - sql_columns
        extra = sql_columns - orm_columns
        if missing or extra:
            mismatches.append(f"{name}: missing={sorted(missing)} extra={sorted(extra)}")

    assert mismatches == []


def test_migration_uses_the_same_check_constraint_names(migration_sql: str) -> None:
    """Check-constraint names are identical in the migration and the ORM."""
    orm_names = {
        constraint.name
        for table in Base.metadata.tables.values()
        for constraint in table.constraints
        if constraint.__class__.__name__ == "CheckConstraint"
    }
    assert orm_names, "the schema must contain check constraints"

    missing = sorted(name for name in orm_names if name not in migration_sql)
    assert missing == []


def test_migration_creates_the_postgis_geometry_columns(migration_sql: str) -> None:
    """Spatial columns are created with the EPSG:4326 SRID and GIST indexes."""
    assert "geometry(POINT,4326)" in migration_sql
    assert "geometry(POLYGON,4326)" in migration_sql
    assert "USING gist" in migration_sql


def test_migration_never_stores_raster_payloads(migration_sql: str) -> None:
    """Raster assets keep metadata only — no binary payload column."""
    raster = [
        body for name, body in _CREATE_TABLE.findall(migration_sql) if name == "raster_assets"
    ]
    assert raster, "the raster_assets table must exist"
    assert "BYTEA" not in raster[0]
    assert "object_key" in raster[0]
    assert "checksum_sha256" in raster[0]


def test_migration_accepts_a_percent_encoded_database_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """URL-encoded characters in a password (`%40` for `@`) must not break Alembic.

    `config.set_main_option` feeds configparser, which treats `%` as
    interpolation syntax; an unescaped URL raises `ValueError` before any
    migration runs.
    """
    encoded = (
        "postgresql+psycopg://postgres:Strong%40Pass%231@db.example.test:6543/agrosat"
        "?sslmode=require"
    )
    monkeypatch.setenv("AGROSAT_DATABASE_URL", encoded)
    get_settings.cache_clear()
    try:
        config = Config(str(ALEMBIC_INI))
        config.set_main_option("script_location", str(ALEMBIC_INI.parent / "migrations"))
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            command.upgrade(config, "head", sql=True)
        assert config.get_main_option("sqlalchemy.url") == encoded
        assert "CREATE TABLE" in buffer.getvalue()
    finally:
        get_settings.cache_clear()
