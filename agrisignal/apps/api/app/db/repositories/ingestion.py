"""Ingestion tracking persistence."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.ingestion import IngestionAttempt, IngestionJob, ProviderStatus


class IngestionRepository:
    """Read/write access to the ingestion tracking tables."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_job(self, job_id: uuid.UUID) -> IngestionJob | None:
        """Return the job with `job_id`, or None."""
        return self._session.get(IngestionJob, job_id)

    def get_job_by_idempotency_key(self, idempotency_key: str) -> IngestionJob | None:
        """Return the job with `idempotency_key`, or None."""
        statement = select(IngestionJob).where(IngestionJob.idempotency_key == idempotency_key)
        return self._session.execute(statement).scalar_one_or_none()

    def add_job(self, job: IngestionJob) -> IngestionJob:
        """Stage a new job for insertion."""
        self._session.add(job)
        return job

    def list_attempts(self, job_id: uuid.UUID) -> list[IngestionAttempt]:
        """Return every attempt of `job_id`, oldest first."""
        statement = (
            select(IngestionAttempt)
            .where(IngestionAttempt.job_id == job_id)
            .order_by(IngestionAttempt.attempt_number)
        )
        return list(self._session.execute(statement).scalars())

    def count_attempts(self, job_id: uuid.UUID) -> int:
        """Return how many attempts `job_id` has."""
        statement = (
            select(func.count())
            .select_from(IngestionAttempt)
            .where(IngestionAttempt.job_id == job_id)
        )
        return int(self._session.execute(statement).scalar_one())

    def add_attempt(self, attempt: IngestionAttempt) -> IngestionAttempt:
        """Stage a new attempt for insertion."""
        self._session.add(attempt)
        return attempt

    def upsert_provider_status(
        self,
        *,
        provider: str,
        dataset_code: str | None,
        status: str,
        succeeded: bool,
        occurred_at: datetime,
        latency_ms: int | None = None,
        error_message: str | None = None,
        details: dict | None = None,
    ) -> ProviderStatus:
        """Insert or update the last known status of a provider/dataset pair."""
        statement = select(ProviderStatus).where(
            ProviderStatus.provider == provider,
            ProviderStatus.dataset_code.is_(dataset_code)
            if dataset_code is None
            else ProviderStatus.dataset_code == dataset_code,
        )
        row = self._session.execute(statement).scalar_one_or_none()
        if row is None:
            row = ProviderStatus(provider=provider, dataset_code=dataset_code)
            self._session.add(row)
        row.status = status
        if succeeded:
            row.last_success_at = occurred_at
        else:
            row.last_failure_at = occurred_at
        row.latency_ms = latency_ms
        row.error_message = error_message
        if details is not None:
            row.details = details
        return row
