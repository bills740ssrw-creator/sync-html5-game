"""Tests for the Huey ingestion task (ADR-0010).

The task is exercised with a fake session and a fake provider, so the queue
behaviour (registration, retry policy, idempotency of the stored rows and
failure reporting) is verified without PostgreSQL.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from app.db.models.farm import Field
from app.db.models.ingestion import IngestionJob
from ingestion import tasks as tasks_module
from ingestion.providers.base import (
    ObservationValue,
    Provenance,
    ProviderCoverage,
    ProviderResult,
)
from ingestion.providers.errors import ProviderTimeoutError
from ingestion.tasks import ingest_power_daily, run_power_ingestion

JOB_ID = uuid.uuid4()
FIELD_ID = uuid.uuid4()

PROVENANCE = Provenance(
    provider="NASA_POWER",
    dataset_code="POWER_AG_DAILY_POINT",
    landing_page="https://power.larc.nasa.gov/",
    documentation_url="https://power.larc.nasa.gov/docs/services/api/",
    license_information="CC BY 4.0",
    attribution="NASA POWER",
    request_url="https://power.larc.nasa.gov/api/temporal/daily/point?...",
    retrieved_at=datetime(2024, 1, 4, tzinfo=UTC),
    native_units={"T2M": "C"},
)


def _fake_session(job: IngestionJob | None = None, field: Field | None = None) -> Mock:
    """Return a session mock that serves one job and one field."""
    session = Mock()
    execute_result = Mock()
    execute_result.scalar_one_or_none.return_value = None
    execute_result.scalars.return_value = []

    def _get(model, primary_key):
        if model is IngestionJob:
            return job
        if model is Field:
            return field
        return None

    session.get.side_effect = _get
    session.execute.return_value = execute_result
    return session


def _job() -> Any:
    """Return a job stand-in with the attributes the task reads."""
    return SimpleNamespace(
        id=JOB_ID,
        provider="NASA_POWER",
        job_type="power_daily_point",
        status="pending",
        idempotency_key="power:daily:key",
        field_id=FIELD_ID,
        requested_by_user_id=uuid.uuid4(),
        requested_start=datetime(2024, 1, 1, tzinfo=UTC),
        requested_end=datetime(2024, 1, 3, tzinfo=UTC),
        requested_parameters={"variables": ["T2M"], "resolution": "daily"},
        attempt_count=0,
        max_attempts=3,
        started_at=None,
        completed_at=None,
        error_detail=None,
    )


def _field() -> Any:
    """Return a field stand-in with the attributes the task reads."""
    return SimpleNamespace(
        id=FIELD_ID,
        farm_id=uuid.uuid4(),
        name="Test field",
        boundary="SRID=4326;POLYGON ((78 20, 78.1 20, 78.1 20.1, 78 20))",
        centroid="SRID=4326;POINT (78.05 20.05)",
        area=1.0,
        area_unit="ha",
    )


def _provider_result() -> ProviderResult:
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
            )
        ],
        provenance=PROVENANCE,
        coverage=ProviderCoverage(
            dataset_code="POWER_AG_DAILY_POINT",
            temporal_resolution="daily",
            start_at=datetime(2024, 1, 1, tzinfo=UTC),
            end_at=datetime(2024, 1, 3, tzinfo=UTC),
            spatial_resolution="0.5 deg latitude x 0.625 deg longitude",
            sources=("MERRA2",),
        ),
        warnings=[],
    )


class _FakeProvider:
    """Provider stub that records the request it received."""

    def __init__(self, result: ProviderResult | None = None, error: Exception | None = None):
        self.result = result
        self.error = error
        self.calls: list[dict[str, object]] = []

    def fetch_daily_point(self, **kwargs: object) -> ProviderResult:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return self.result


def test_task_is_registered_with_a_retry_policy() -> None:
    """The task is registered under a stable name and retries with backoff."""
    assert ingest_power_daily.name == "ingest_power_daily"
    assert ingest_power_daily.retries == 3
    assert ingest_power_daily.retry_delay == 10
    # Huey keeps the backoff multiplier on the generated task class.
    assert ingest_power_daily.task_class.default_retry_backoff == 2


def test_task_stores_observations_with_provenance() -> None:
    """A successful run stores the observation and closes the job."""
    job = _job()
    field = _field()
    session = _fake_session(job=job, field=field)
    provider = _FakeProvider(_provider_result())

    outcome = run_power_ingestion(
        JOB_ID,
        session_factory=lambda: session,
        provider=provider,  # type: ignore[arg-type]
    )

    assert outcome["written"] == 1
    assert job.status == "succeeded"
    assert job.completed_at is not None

    # The provider was asked for the centroid of the field.
    assert provider.calls[0]["latitude"] == pytest.approx(20.05)
    assert provider.calls[0]["longitude"] == pytest.approx(78.05)
    assert provider.calls[0]["start_date"] == date(2024, 1, 1)
    assert provider.calls[0]["parameters"] == ("T2M",)

    # The observation was staged with its provenance.
    added = [call.args[0] for call in session.add_all.call_args_list]
    observations = [row for call in added for row in call]
    assert observations, "the observation must be staged for insertion"
    assert observations[0].value == 20.24
    assert observations[0].unit == "degC"
    assert observations[0].provenance["provider"] == "NASA_POWER"
    assert observations[0].missing_data_reason is None


def test_provider_failure_is_recorded_and_re_raised_for_the_queue() -> None:
    """A failed attempt is recorded in the job and the error propagates."""
    job = _job()
    field = _field()
    session = _fake_session(job=job, field=field)
    provider = _FakeProvider(error=ProviderTimeoutError("timeout requesting POWER"))

    with pytest.raises(ProviderTimeoutError):
        run_power_ingestion(
            JOB_ID,
            session_factory=lambda: session,
            provider=provider,  # type: ignore[arg-type]
        )

    assert job.status == "failed"
    assert job.error_detail is not None
    assert job.error_detail["error_type"] == "ProviderTimeoutError"
    assert "timeout" in job.error_detail["message"]


def test_failure_recording_rolls_back_an_aborted_transaction_first() -> None:
    """A database failure must not prevent the attempt/job failure being stored."""
    order: list[str] = []
    session = _fake_session(job=_job())
    session.rollback.side_effect = lambda: order.append("rollback")
    session.commit.side_effect = lambda: order.append("commit")

    tasks_module._record_failure(
        session,
        job_id=JOB_ID,
        attempt=None,
        error=RuntimeError("flush failed"),
        duration_ms=5,
    )

    session.rollback.assert_called_once()
    assert order[0] == "rollback"
    assert "commit" in order


def test_firms_failure_recording_rolls_back_an_aborted_transaction_first() -> None:
    """The FIRMS failure path gets the same transaction cleanup."""
    order: list[str] = []
    session = _fake_session(job=_job())
    session.rollback.side_effect = lambda: order.append("rollback")
    session.commit.side_effect = lambda: order.append("commit")

    tasks_module._record_firms_failure(
        session,
        job_id=JOB_ID,
        attempt=None,
        error=RuntimeError("flush failed"),
        duration_ms=5,
    )

    session.rollback.assert_called_once()
    assert order[0] == "rollback"
    assert "commit" in order


def test_missing_job_is_reported() -> None:
    """A job that no longer exists fails loudly instead of writing anything."""
    session = _fake_session(job=None, field=None)

    with pytest.raises(Exception) as excinfo:
        run_power_ingestion(
            JOB_ID,
            session_factory=lambda: session,
            provider=_FakeProvider(),  # type: ignore[arg-type]
        )

    assert "not found" in str(excinfo.value)
    session.add_all.assert_not_called()
