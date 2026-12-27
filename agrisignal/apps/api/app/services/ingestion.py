"""Ingestion service.

The service owns the ingestion lifecycle:

1. the API records an idempotent *job* and enqueues the worker task,
2. the worker starts an *attempt*, fetches from the provider adapter and
   hands the result back here,
3. the service stores the observations with their provenance, updates the
   dataset-specific coverage, and closes the job.

Provider I/O lives in `workers/ingestion/providers`; this module never calls an
external API. The data it receives is provider-neutral so the API process and
the worker process can share it.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.db.models.dataset import Dataset
from app.db.models.ingestion import IngestionAttempt, IngestionJob
from app.db.models.observation import Observation
from app.db.repositories.datasets import CoverageRepository, ObservationRepository
from app.db.repositories.farms import FieldRepository
from app.db.repositories.ingestion import IngestionRepository
from app.services.datasets import DatasetService

logger = get_logger(__name__)

POWER_PROVIDER = "NASA_POWER"
POWER_DAILY_DATASET_CODE = "POWER_AG_DAILY_POINT"
MAX_DATE_RANGE_DAYS = 366


@dataclass(frozen=True)
class IngestedObservation:
    """One provider value, in a provider-neutral shape."""

    variable: str
    value: float | None
    unit: str | None
    native_unit: str | None
    observed_at: datetime
    period_end: datetime | None
    observation_type: str
    quality_flags: dict = field(default_factory=dict)
    missing_data_reason: str | None = None


@dataclass(frozen=True)
class IngestedCoverage:
    """What the provider reported about the coverage of a request."""

    temporal_resolution: str
    start_at: datetime | None = None
    end_at: datetime | None = None
    spatial_resolution: str | None = None
    sources: tuple[str, ...] = ()
    status: str = "available"


@dataclass(frozen=True)
class IngestionOutcome:
    """What one ingestion run produced."""

    written: int
    skipped: int
    missing: int
    dataset_code: str


@dataclass(frozen=True)
class RequestedJob:
    """Result of an idempotent ingestion request.

    ``created`` is False when an identical earlier request returned the
    existing job; callers must not enqueue such a job again.
    """

    job: IngestionJob
    created: bool


def observation_idempotency_key(
    *,
    dataset_code: str,
    field_id: uuid.UUID | None,
    variable: str,
    observation_type: str,
    observed_at: datetime,
) -> str:
    """Build the deterministic natural key of an observation.

    Re-running the same ingestion must not duplicate rows, so the key is
    derived from the dataset, the field, the variable, the type and the start
    of the observation period.
    """
    raw = (
        f"{dataset_code}|{field_id or 'global'}|{variable}"
        f"|{observation_type}|{observed_at.isoformat()}"
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"{dataset_code}:{variable}:{digest}"


def nominal_resolution_degrees(resolution_text: str | None) -> float | None:
    """Return the nominal grid spacing in degrees from a resolution string."""
    if not resolution_text:
        return None
    for token in resolution_text.replace("(", " ").replace(")", " ").split():
        try:
            return float(token)
        except ValueError:
            continue
    return None


class IngestionService:
    """Record, track and complete ingestion jobs."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._jobs = IngestionRepository(session)
        self._fields = FieldRepository(session)
        self._observations = ObservationRepository(session)
        self._coverage = CoverageRepository(session)
        self._datasets = DatasetService(session)

    # --- request -------------------------------------------------------------

    def request_power_ingestion(
        self,
        *,
        user_id: uuid.UUID,
        field_id: uuid.UUID,
        start_date: date,
        end_date: date,
        parameters: tuple[str, ...] | None = None,
    ) -> RequestedJob:
        """Record an idempotent NASA POWER ingestion job for one field."""
        field = self._fields.get_owned(field_id, user_id)
        if field is None:
            raise NotFoundError("field not found")
        if end_date < start_date:
            raise ValidationError("end_date must not be before start_date")
        if (end_date - start_date).days + 1 > MAX_DATE_RANGE_DAYS:
            raise ValidationError(
                f"the requested date range must not exceed {MAX_DATE_RANGE_DAYS} days"
            )

        codes = tuple(parameters) if parameters else self._default_parameters()
        self._validate_parameters(codes)

        idempotency_key = (
            f"{POWER_PROVIDER}:daily:{field_id}:{start_date.isoformat()}:"
            f"{end_date.isoformat()}:{','.join(sorted(codes))}"
        )
        existing = self._jobs.get_job_by_idempotency_key(idempotency_key)
        if existing is not None:
            return RequestedJob(job=existing, created=False)

        job = IngestionJob(
            provider=POWER_PROVIDER,
            job_type="power_daily_point",
            status="pending",
            idempotency_key=idempotency_key,
            field_id=field_id,
            requested_by_user_id=user_id,
            requested_start=datetime(start_date.year, start_date.month, start_date.day, tzinfo=UTC),
            requested_end=datetime(end_date.year, end_date.month, end_date.day, tzinfo=UTC),
            requested_parameters={"variables": list(codes), "resolution": "daily"},
            max_attempts=3,
        )
        self._jobs.add_job(job)
        try:
            self._session.commit()
        except IntegrityError:
            # A concurrent identical request may have won the unique-key race;
            # return its job instead of failing this caller.
            self._session.rollback()
            existing = self._jobs.get_job_by_idempotency_key(idempotency_key)
            if existing is not None:
                return RequestedJob(job=existing, created=False)
            raise
        self._session.refresh(job)
        logger.info(
            "ingestion.job.created",
            job_id=str(job.id),
            provider=job.provider,
            field_id=str(field_id),
            start=start_date.isoformat(),
            end=end_date.isoformat(),
            parameters=list(codes),
        )
        return RequestedJob(job=job, created=True)

    @staticmethod
    def _default_parameters() -> tuple[str, ...]:
        # Imported lazily: the catalogue lives with the provider adapter and is
        # the single source of truth for what NASA POWER publishes.
        from ingestion.providers.parameters import DEFAULT_DAILY_PARAMETERS

        return DEFAULT_DAILY_PARAMETERS

    @staticmethod
    def _validate_parameters(codes: tuple[str, ...]) -> None:
        from ingestion.providers.parameters import validate_parameters

        try:
            validate_parameters(codes, "daily")
        except ValueError as exc:
            # An unknown or unavailable parameter code is a client error, not a
            # server error: the caller asked for something POWER does not publish.
            raise ValidationError(str(exc)) from exc

    # --- execution ------------------------------------------------------------

    def start_attempt(self, job_id: uuid.UUID) -> IngestionAttempt:
        """Mark a job as running and open a new attempt."""
        job = self._jobs.get_job(job_id)
        if job is None:
            raise NotFoundError("ingestion job not found")
        job.attempt_count = job.attempt_count + 1
        job.status = "running"
        if job.started_at is None:
            job.started_at = datetime.now(UTC)
        attempt = IngestionAttempt(
            job_id=job.id,
            attempt_number=job.attempt_count,
            status="running",
            started_at=datetime.now(UTC),
        )
        self._jobs.add_attempt(attempt)
        self._session.commit()
        self._session.refresh(attempt)
        return attempt

    def finish_attempt(
        self,
        attempt: IngestionAttempt,
        *,
        status: str,
        duration_ms: int | None = None,
        error_type: str | None = None,
        error_message: str | None = None,
        http_status: int | None = None,
        records_written: int = 0,
    ) -> IngestionAttempt:
        """Close an attempt and record its outcome."""
        attempt.status = status
        attempt.completed_at = datetime.now(UTC)
        attempt.duration_ms = duration_ms
        attempt.error_type = error_type
        attempt.error_message = error_message
        attempt.http_status = http_status
        attempt.records_written = records_written
        self._session.commit()
        return attempt

    def store_result(
        self,
        *,
        job_id: uuid.UUID,
        dataset: Dataset,
        observations: list[IngestedObservation],
        provenance: dict,
        coverage: IngestedCoverage,
        field_boundary_ewkt: str | None = None,
    ) -> IngestionOutcome:
        """Persist observations, coverage and freshness for a finished job."""
        job = self._jobs.get_job(job_id)
        if job is None:
            raise NotFoundError("ingestion job not found")

        field_id = job.field_id
        keys = [
            observation_idempotency_key(
                dataset_code=dataset.dataset_code,
                field_id=field_id,
                variable=observation.variable,
                observation_type=observation.observation_type,
                observed_at=observation.observed_at,
            )
            for observation in observations
        ]
        existing_keys = self._observations.existing_idempotency_keys(keys)

        written = 0
        skipped = 0
        missing = 0
        rows: list[Observation] = []
        latest_observed: dict[str, datetime] = {}
        for observation, key in zip(observations, keys, strict=True):
            if key in existing_keys:
                skipped += 1
                continue
            if observation.value is None:
                missing += 1
            quality_flags = dict(observation.quality_flags)
            if observation.native_unit:
                quality_flags.setdefault("native_unit", observation.native_unit)
            row = Observation(
                dataset_id=dataset.id,
                field_id=field_id,
                idempotency_key=key,
                observation_type=observation.observation_type,
                variable=observation.variable,
                value=observation.value,
                unit=observation.unit,
                observed_at=observation.observed_at,
                period_end=observation.period_end,
                spatial_resolution=nominal_resolution_degrees(coverage.spatial_resolution),
                quality_flags=quality_flags,
                provenance=provenance,
                missing_data_reason=observation.missing_data_reason,
            )
            rows.append(row)
            written += 1
            if observation.value is not None:
                # A missing observation is not fresh data: it must not move
                # the variable's latest observed timestamp forward.
                current = latest_observed.get(observation.variable)
                if current is None or observation.observed_at > current:
                    latest_observed[observation.variable] = observation.observed_at

        if rows:
            self._observations.add_all(rows)

        now = datetime.now(UTC)
        if coverage.start_at and coverage.end_at:
            self._coverage.upsert_temporal(
                dataset_id=dataset.id,
                start_at=coverage.start_at,
                end_at=coverage.end_at,
                status="complete" if missing == 0 else "gappy",
                actual_count=written,
            )
        if field_boundary_ewkt:
            self._coverage.upsert_spatial(
                dataset_id=dataset.id,
                geometry_ewkt=field_boundary_ewkt,
                status="available",
                valid_from=coverage.start_at,
                valid_to=coverage.end_at,
            )
        for variable, observed_at in latest_observed.items():
            self._coverage.upsert_freshness(
                dataset_id=dataset.id,
                variable=variable,
                latest_observed_at=observed_at,
                latest_ingested_at=now,
                status="fresh",
            )
        if missing:
            self._coverage.record_quality(
                dataset_id=dataset.id,
                variable="*",
                quality_flag="missing_data",
                count=missing,
                details={"reason": "provider_fill_value"},
            )

        job.status = "succeeded"
        job.completed_at = now
        job.error_detail = None
        self._session.commit()

        logger.info(
            "ingestion.result.stored",
            job_id=str(job.id),
            dataset=dataset.dataset_code,
            written=written,
            skipped=skipped,
            missing=missing,
        )
        return IngestionOutcome(
            written=written,
            skipped=skipped,
            missing=missing,
            dataset_code=dataset.dataset_code,
        )

    def record_failure(
        self,
        *,
        job_id: uuid.UUID,
        error_type: str,
        error_message: str,
    ) -> IngestionJob:
        """Mark a job as failed and store the error detail."""
        job = self._jobs.get_job(job_id)
        if job is None:
            raise NotFoundError("ingestion job not found")
        job.status = "failed"
        job.completed_at = datetime.now(UTC)
        job.error_detail = {"error_type": error_type, "message": error_message[:2000]}
        self._session.commit()
        logger.warning(
            "ingestion.job.failed",
            job_id=str(job.id),
            error_type=error_type,
            message=error_message[:500],
        )
        return job

    def record_provider_status(
        self,
        *,
        provider: str,
        dataset_code: str | None,
        succeeded: bool,
        latency_ms: int | None = None,
        error_message: str | None = None,
        details: dict | None = None,
    ) -> None:
        """Update the last observed health of a provider/dataset pair."""
        self._jobs.upsert_provider_status(
            provider=provider,
            dataset_code=dataset_code,
            status="available" if succeeded else "unavailable",
            succeeded=succeeded,
            occurred_at=datetime.now(UTC),
            latency_ms=latency_ms,
            error_message=error_message,
            details=details,
        )
        self._session.commit()

    # --- reads ----------------------------------------------------------------

    def get_job(self, *, job_id: uuid.UUID, owner_id: uuid.UUID) -> IngestionJob:
        """Return one of the caller's ingestion jobs, or raise `NotFoundError`."""
        job = self._jobs.get_job(job_id)
        if job is None:
            raise NotFoundError("ingestion job not found")
        if job.requested_by_user_id != owner_id:
            # Do not disclose the existence of another user's job.
            raise NotFoundError("ingestion job not found")
        return job

    def list_attempts(self, job_id: uuid.UUID) -> list[IngestionAttempt]:
        """Return every attempt of a job."""
        return self._jobs.list_attempts(job_id)
