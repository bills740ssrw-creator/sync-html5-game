r"""Enqueue-and-execute integration test for the NASA POWER ingestion task.

Requires PostgreSQL + PostGIS. The provider is replaced by a deterministic
stub, so the test never touches the network — it proves that the Huey task,
the repositories and the database work together, and that a re-run does not
duplicate observations.

Run it with:

    $env:AGROSAT_DATABASE_URL = "postgresql+psycopg://agrosat:agrosat@localhost:5432/agrosat"
    .\.venv\Scripts\alembic.exe -c apps\api\alembic.ini upgrade head
    .\.venv\Scripts\python.exe -m pytest tests\integration -q
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any, cast

import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.db import dispose_engine
from app.db.models.dataset import Dataset
from app.db.models.farm import Farm, Field
from app.db.models.ingestion import IngestionAttempt, IngestionJob
from app.db.models.observation import Observation
from app.db.models.user import User
from app.services.ingestion import IngestionService
from ingestion.providers.base import (
    ObservationValue,
    Provenance,
    ProviderCoverage,
    ProviderResult,
)

pytestmark = pytest.mark.integration

BOUNDARY_EWKT = "SRID=4326;POLYGON ((78 20, 78.1 20, 78.1 20.1, 78 20.1, 78 20))"
CENTROID_EWKT = "SRID=4326;POINT (78.05 20.05)"


class _StubProvider:
    """Provider stub returning two fixed observations — no network involved."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def fetch_daily_point(self, **kwargs: Any) -> ProviderResult:
        self.calls.append(kwargs)
        return ProviderResult(
            observations=[
                ObservationValue(
                    variable="T2M",
                    value=20.24,
                    unit="degC",
                    native_unit="C",
                    observed_at=datetime(2024, 1, 1, tzinfo=UTC),
                    period_end=datetime(2024, 1, 2, tzinfo=UTC),
                    observation_type="daily_mean",
                    quality_flags={"source": ["MERRA2"]},
                ),
                ObservationValue(
                    variable="T2M",
                    value=None,
                    unit=None,
                    native_unit="C",
                    observed_at=datetime(2024, 1, 2, tzinfo=UTC),
                    period_end=datetime(2024, 1, 3, tzinfo=UTC),
                    observation_type="daily_mean",
                    quality_flags={"source": ["MERRA2"]},
                    missing_data_reason="provider_fill_value",
                ),
            ],
            provenance=Provenance(
                provider="NASA_POWER",
                dataset_code="POWER_AG_DAILY_POINT",
                landing_page="https://power.larc.nasa.gov/",
                documentation_url="https://power.larc.nasa.gov/docs/services/api/",
                license_information="CC BY 4.0",
                attribution="NASA POWER",
                request_url="https://power.larc.nasa.gov/api/temporal/daily/point?...",
                retrieved_at=datetime(2024, 1, 3, tzinfo=UTC),
                native_units={"T2M": "C"},
            ),
            coverage=ProviderCoverage(
                dataset_code="POWER_AG_DAILY_POINT",
                temporal_resolution="daily",
                start_at=datetime(2024, 1, 1, tzinfo=UTC),
                end_at=datetime(2024, 1, 2, tzinfo=UTC),
                spatial_resolution="0.5 deg latitude x 0.625 deg longitude",
                sources=("MERRA2",),
            ),
            warnings=[],
        )


def _seed(session: Session) -> tuple[uuid.UUID, uuid.UUID]:
    """Create a user, a farm and a field; return the user and field ids."""
    user = User(
        email=f"ingestion-{uuid.uuid4().hex[:8]}@example.test",
        password_hash="$argon2id$integration-test",
        display_name="Integration User",
        preferred_language="en",
    )
    session.add(user)
    session.flush()
    farm = Farm(owner_id=user.id, name="Integration Farm", country_code="IN")
    session.add(farm)
    session.flush()
    field = Field(
        farm_id=farm.id,
        name="Integration Field",
        boundary=cast(Any, BOUNDARY_EWKT),
        centroid=cast(Any, CENTROID_EWKT),
        area=1.0,
        area_unit="ha",
    )
    session.add(field)
    session.commit()
    return user.id, field.id


def test_task_stores_observations_and_is_idempotent(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A queued task writes provenance-complete observations exactly once."""
    from ingestion import tasks

    with Session(engine) as session:
        user_id, field_id = _seed(session)
        requested = IngestionService(session).request_power_ingestion(
            user_id=user_id,
            field_id=field_id,
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 2),
            parameters=("T2M",),
        )
        job_id = requested.job.id

    provider = _StubProvider()
    monkeypatch.setattr(tasks, "build_power_provider", lambda *args, **kwargs: provider)

    huey = tasks.huey
    previous_immediate = huey.immediate
    huey.immediate = True  # execute the task inline, through the real queue
    try:
        tasks.ingest_power_daily(str(job_id))
        # A second run of the same job must not duplicate any observation.
        tasks.ingest_power_daily(str(job_id))
    finally:
        huey.immediate = previous_immediate
        dispose_engine()

    with Session(engine) as session:
        stored_job = session.get(IngestionJob, job_id)
        assert stored_job is not None
        assert stored_job.status == "succeeded"

        attempts = session.execute(
            select(IngestionAttempt).where(IngestionAttempt.job_id == job_id)
        ).scalars()
        assert len(list(attempts)) >= 1

        observations = session.execute(
            select(Observation).where(Observation.field_id == field_id)
        ).scalars()
        rows = list(observations)
        assert len(rows) == 2, "the second run must not duplicate rows"

        values = {row.observed_at.date(): row for row in rows}
        present = values[date(2024, 1, 1)]
        assert present.value == 20.24
        assert present.unit == "degC"
        assert present.provenance["provider"] == "NASA_POWER"
        assert present.missing_data_reason is None

        missing = values[date(2024, 1, 2)]
        assert missing.value is None, "a missing value is never stored as zero"
        assert missing.missing_data_reason == "provider_fill_value"

        datasets = session.execute(
            select(func.count()).select_from(Dataset).where(Dataset.provider == "NASA_POWER")
        ).scalar_one()
        assert int(datasets) >= 1
