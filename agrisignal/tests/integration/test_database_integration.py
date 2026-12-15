"""Integration tests against a live PostgreSQL + PostGIS instance.

Skipped (never failed) when no database is configured or reachable, so the
default `pytest` run works on a fresh clone without infrastructure.

Run them with:

    $env:AGRISIGNAL_DATABASE_URL = "postgresql+psycopg://agrisignal:agrisignal@localhost:5432/agrisignal"
    .\\.venv\\Scripts\alembic.exe -c apps\api\alembic.ini upgrade head
    .\\.venv\\Scripts\\python.exe -m pytest tests\\integration -q
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine

pytestmark = pytest.mark.integration

M2_TABLES = (
    "users",
    "farms",
    "fields",
    "crop_cycles",
    "datasets",
    "observations",
    "raster_assets",
    "spatial_coverage",
    "temporal_coverage",
    "provider_availability",
    "acquisition_status",
    "data_freshness",
    "quality_information",
    "ingestion_jobs",
    "ingestion_attempts",
    "provider_status",
)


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


def test_milestone2_tables_exist(engine: Engine) -> None:
    """Every Milestone 2 table is created by the migrations."""
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
        ).scalars()
        present = set(rows)
    missing = [name for name in M2_TABLES if name not in present]
    assert missing == []


def test_geometry_columns_use_srid_4326(engine: Engine) -> None:
    """Spatial columns store WGS84 geometry, not an unspecified CRS."""
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT f_table_name, f_geometry_column, srid "
                "FROM geometry_columns "
                "WHERE f_table_name IN ('farms', 'fields')"
            )
        ).all()
    assert rows, "PostGIS must expose the geometry columns of farms and fields"
    assert all(int(row.srid) == 4326 for row in rows)


def test_spatial_columns_have_gist_indexes(engine: Engine) -> None:
    """Spatial queries need an index; the migration creates GIST indexes."""
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT indexname, indexdef FROM pg_indexes "
                "WHERE schemaname = 'public' AND indexdef ILIKE '%gist%'"
            )
        ).all()
    definitions = " ".join(row.indexdef for row in rows)
    assert "farms" in definitions
    assert "fields" in definitions


def test_observation_table_enforces_the_data_quality_rules(engine: Engine) -> None:
    """Missing values need a reason, values need a unit, rows need provenance."""
    with engine.connect() as connection:
        constraints = connection.execute(
            text(
                "SELECT constraint_name FROM information_schema.table_constraints "
                "WHERE table_name = 'observations' AND constraint_type = 'CHECK'"
            )
        ).scalars()
        names = set(constraints)
    assert "ck_observations_value_or_missing_reason" in names
    assert "ck_observations_reason_only_when_missing" in names
    assert "ck_observations_value_has_unit" in names
    assert "ck_observations_provenance_required" in names


def test_foreign_keys_and_unique_constraints_exist(engine: Engine) -> None:
    """The schema declares its relationships and uniqueness rules."""
    with engine.connect() as connection:
        foreign_keys = connection.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.table_constraints "
                "WHERE table_schema = 'public' AND constraint_type = 'FOREIGN KEY'"
            )
        ).scalar_one()
        unique_keys = connection.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.table_constraints "
                "WHERE table_schema = 'public' AND constraint_type = 'UNIQUE'"
            )
        ).scalar_one()
    assert int(foreign_keys) >= 10
    assert int(unique_keys) >= 8


def test_owner_scoped_reads_never_return_another_users_farm(engine: Engine) -> None:
    """A farm is reachable only through its owner."""
    from sqlalchemy.orm import Session

    from app.db.repositories.farms import FarmRepository

    with Session(engine) as session:
        # Start from a clean slate: a previous run that crashed before its
        # cleanup must not make this test fail on the unique email.
        session.execute(
            text("DELETE FROM users WHERE email IN ('owner@example.test', 'other@example.test')")
        )
        session.commit()
        owner = session.execute(
            text(
                "INSERT INTO users (id, email, password_hash, display_name, "
                "preferred_language, is_active, created_at, updated_at) "
                "VALUES (gen_random_uuid(), 'owner@example.test', 'x', 'Owner', "
                "'en', true, now(), now()) RETURNING id"
            )
        ).scalar_one()
        other = session.execute(
            text(
                "INSERT INTO users (id, email, password_hash, display_name, "
                "preferred_language, is_active, created_at, updated_at) "
                "VALUES (gen_random_uuid(), 'other@example.test', 'x', 'Other', "
                "'en', true, now(), now()) RETURNING id"
            )
        ).scalar_one()
        farm_id = session.execute(
            text(
                "INSERT INTO farms (id, owner_id, name, country_code, created_at, updated_at) "
                "VALUES (gen_random_uuid(), :owner, 'Integration Farm', 'IN', now(), now()) "
                "RETURNING id"
            ),
            {"owner": owner},
        ).scalar_one()
        session.commit()

        try:
            repository = FarmRepository(session)
            assert repository.get_owned(farm_id, owner) is not None
            # Another owner never receives the row — not even a redacted one.
            assert repository.get_owned(farm_id, other) is None
        finally:
            # Leave the database as it was found, so the test can be run again.
            session.execute(
                text("DELETE FROM users WHERE id IN (:owner, :other)"),
                {"owner": owner, "other": other},
            )
            session.commit()


def test_huey_queue_tables_are_created_on_demand(engine: Engine) -> None:
    """The worker creates its PostgreSQL queue tables idempotently."""
    from app.core.queue import ensure_queue_ready, get_huey

    ensure_queue_ready(get_huey())
    with engine.connect() as connection:
        tables = set(
            connection.execute(
                text(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
                )
            ).scalars()
        )
    assert "huey_task" in tables
    assert "huey_schedule" in tables
