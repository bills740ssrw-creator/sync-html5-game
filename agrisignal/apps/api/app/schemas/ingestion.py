"""Ingestion request and response schemas."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PowerIngestionRequest(BaseModel):
    """Payload requesting NASA POWER daily data for one field."""

    field_id: UUID
    start_date: date
    end_date: date
    parameters: list[str] | None = None


class IngestionAttemptResponse(BaseModel):
    """One execution attempt of an ingestion job."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID
    attempt_number: int
    status: str
    started_at: datetime
    completed_at: datetime | None
    duration_ms: int | None
    error_type: str | None
    error_message: str | None
    http_status: int | None
    records_written: int


class IngestionJobResponse(BaseModel):
    """Public representation of an ingestion job."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: str
    job_type: str
    status: str
    field_id: UUID | None
    requested_start: datetime | None
    requested_end: datetime | None
    attempt_count: int
    max_attempts: int
    started_at: datetime | None
    completed_at: datetime | None
    error_detail: dict | None
    # Creation timestamp supplied by the ORM model. It remains optional so
    # transient jobs that have not been persisted can still be represented.
    created_at: datetime | None = None


class IngestionJobDetailResponse(IngestionJobResponse):
    """An ingestion job together with all of its execution attempts."""

    attempts: list[IngestionAttemptResponse] = Field(default_factory=list)
