"""Unit tests for the ingestion service (no database required).

The repositories are replaced by mocks so the business rules — idempotency,
failure reporting and the "missing data is never zero" rule — can be verified
without PostgreSQL.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.core.errors import ValidationError
from app.db.models.dataset import Dataset
from app.services.ingestion import (
    IngestedCoverage,
    IngestedObservation,
    IngestionService,
    nominal_resolution_degrees,
    observation_idempotency_key,
)

OBSERVED_AT = datetime(2024, 1, 1, tzinfo=UTC)


def _dataset() -> Dataset:
    return Dataset(
        id=uuid.uuid4(),
        provider="NASA_POWER",
        dataset_code="POWER_AG_DAILY_POINT",
        name="NASA POWER daily point data (AG community)",
        license_information="CC BY 4.0",
    )


def _observation(value: float | None, *, reason: str | None = None) -> IngestedObservation:
    return IngestedObservation(
        variable="T2M",
        value=value,
        unit="degC" if value is not None else None,
        native_unit="C",
        observed_at=OBSERVED_AT,
        period_end=OBSERVED_AT,
        observation_type="daily_mean",
        quality_flags={"source": ["MERRA2"]},
        missing_data_reason=reason,
    )


def test_observation_idempotency_key_is_deterministic() -> None:
    """The same observation always produces the same natural key."""
    field_id = uuid.uuid4()
    first = observation_idempotency_key(
        dataset_code="POWER_AG_DAILY_POINT",
        field_id=field_id,
        variable="T2M",
        observation_type="daily_mean",
        observed_at=OBSERVED_AT,
    )
    second = observation_idempotency_key(
        dataset_code="POWER_AG_DAILY_POINT",
        field_id=field_id,
        variable="T2M",
        observation_type="daily_mean",
        observed_at=OBSERVED_AT,
    )
    assert first == second


def test_observation_idempotency_key_separates_variables_and_times() -> None:
    """Different variables and different times never share a key."""
    field_id = uuid.uuid4()
    base = observation_idempotency_key(
        dataset_code="POWER_AG_DAILY_POINT",
        field_id=field_id,
        variable="T2M",
        observation_type="daily_mean",
        observed_at=OBSERVED_AT,
    )
    other_variable = observation_idempotency_key(
        dataset_code="POWER_AG_DAILY_POINT",
        field_id=field_id,
        variable="RH2M",
        observation_type="daily_mean",
        observed_at=OBSERVED_AT,
    )
    other_time = observation_idempotency_key(
        dataset_code="POWER_AG_DAILY_POINT",
        field_id=field_id,
        variable="T2M",
        observation_type="daily_mean",
        observed_at=datetime(2024, 1, 2, tzinfo=UTC),
    )
    assert base != other_variable
    assert base != other_time


def test_nominal_resolution_degrees_reads_the_leading_number() -> None:
    """The nominal grid spacing is extracted from the resolution description."""
    assert nominal_resolution_degrees("0.5 deg latitude x 0.625 deg longitude") == 0.5
    assert nominal_resolution_degrees("1 deg x 1 deg (~111 km)") == 1.0
    assert nominal_resolution_degrees(None) is None


def test_unknown_parameter_code_is_rejected_as_a_validation_error() -> None:
    """A parameter POWER does not publish is a client error, not a crash."""
    session = Mock()
    service = IngestionService(session)
    service._fields = Mock()  # noqa: SLF001
    service._fields.get_owned.return_value = SimpleNamespace(id=uuid.uuid4())

    with pytest.raises(ValidationError) as excinfo:
        service.request_power_ingestion(
            user_id=uuid.uuid4(),
            field_id=uuid.uuid4(),
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 2),
            parameters=("NOT_A_POWER_PARAMETER",),
        )

    assert "NOT_A_POWER_PARAMETER" in str(excinfo.value)


def test_record_failure_marks_the_job_failed_and_keeps_the_error() -> None:
    """A failed job keeps its error detail for the API to report."""
    session = Mock()
    service = IngestionService(session)
    job = SimpleNamespace(id=uuid.uuid4(), status="running", error_detail=None, completed_at=None)
    service._jobs = Mock()  # noqa: SLF001 - repository replaced for the unit test
    service._jobs.get_job.return_value = job

    service.record_failure(job_id=job.id, error_type="ProviderTimeoutError", error_message="boom")

    assert job.status == "failed"
    assert job.error_detail == {"error_type": "ProviderTimeoutError", "message": "boom"}
    session.commit.assert_called_once()


def test_store_result_writes_missing_values_as_missing_not_zero() -> None:
    """A provider fill value becomes an explicit missing observation."""
    session = Mock()
    service = IngestionService(session)
    dataset = _dataset()
    job = SimpleNamespace(
        id=uuid.uuid4(),
        field_id=uuid.uuid4(),
        status="running",
        error_detail=None,
        completed_at=None,
    )

    service._jobs = Mock()  # noqa: SLF001
    service._jobs.get_job.return_value = job
    service._observations = Mock()  # noqa: SLF001
    service._observations.existing_idempotency_keys.return_value = set()
    service._coverage = Mock()  # noqa: SLF001

    outcome = service.store_result(
        job_id=job.id,
        dataset=dataset,
        observations=[_observation(20.24), _observation(None, reason="provider_fill_value")],
        provenance={"provider": "NASA_POWER"},
        coverage=IngestedCoverage(temporal_resolution="daily"),
    )

    stored = service._observations.add_all.call_args.args[0]  # noqa: SLF001
    assert outcome.written == 2
    assert outcome.missing == 1
    values = [row.value for row in stored]
    assert values == [20.24, None]
    assert stored[1].missing_data_reason == "provider_fill_value"
    assert stored[1].provenance == {"provider": "NASA_POWER"}


def test_store_result_is_idempotent() -> None:
    """Re-running an ingestion does not duplicate existing observations."""
    session = Mock()
    service = IngestionService(session)
    dataset = _dataset()
    job = SimpleNamespace(
        id=uuid.uuid4(),
        field_id=uuid.uuid4(),
        status="running",
        error_detail=None,
        completed_at=None,
    )

    service._jobs = Mock()  # noqa: SLF001
    service._jobs.get_job.return_value = job
    service._observations = Mock()  # noqa: SLF001
    service._coverage = Mock()  # noqa: SLF001

    observation = _observation(20.24)
    key = observation_idempotency_key(
        dataset_code=dataset.dataset_code,
        field_id=job.field_id,
        variable=observation.variable,
        observation_type=observation.observation_type,
        observed_at=observation.observed_at,
    )
    service._observations.existing_idempotency_keys.return_value = {key}

    outcome = service.store_result(
        job_id=job.id,
        dataset=dataset,
        observations=[observation],
        provenance={"provider": "NASA_POWER"},
        coverage=IngestedCoverage(temporal_resolution="daily"),
    )

    assert outcome.written == 0
    assert outcome.skipped == 1
    service._observations.add_all.assert_not_called()
