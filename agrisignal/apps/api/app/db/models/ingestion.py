"""Ingestion tracking.

Three tables answer "what did we ask for, what happened, and how healthy is
the provider":

* `ingestion_jobs` — one logical request (idempotent by natural key),
* `ingestion_attempts` — one execution attempt of that request,
* `provider_status` — the last observed state of a provider/dataset pair.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import TimestampMixin

JOB_STATUSES = ("pending", "running", "succeeded", "failed", "partial")
ATTEMPT_STATUSES = ("running", "succeeded", "failed", "skipped")
PROVIDER_STATUSES = ("available", "degraded", "unavailable")


class IngestionJob(Base, TimestampMixin):
    """One logical ingestion request; re-running it is a no-op by design."""

    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'partial')",
            name="status_valid",
        ),
        Index("ix_ingestion_jobs_dataset_id", "dataset_id"),
        Index("ix_ingestion_jobs_field_id", "field_id"),
        Index("ix_ingestion_jobs_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True
    )
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    # Natural key of the request: identical requests reuse the same job.
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)

    field_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fields.id", ondelete="SET NULL"), nullable=True
    )
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    requested_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Provider parameters requested for this job, e.g. {"variables": ["T2M"]}.
    requested_parameters: Mapped[dict | None] = mapped_column(JSONB)
    requested_point: Mapped[Geometry | None] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=False), nullable=True
    )
    requested_area: Mapped[Geometry | None] = mapped_column(
        Geometry("POLYGON", srid=4326, spatial_index=False), nullable=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_detail: Mapped[dict | None] = mapped_column(JSONB)

    dataset = relationship("Dataset")
    field = relationship("Field")
    attempts: Mapped[list[IngestionAttempt]] = relationship(
        "IngestionAttempt", back_populates="job", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<IngestionJob {self.job_type} status={self.status!r}>"


class IngestionAttempt(Base, TimestampMixin):
    """A single execution attempt of an ingestion job."""

    __tablename__ = "ingestion_attempts"
    __table_args__ = (
        UniqueConstraint("job_id", "attempt_number", name="uq_ingestion_attempts_job_number"),
        Index("ix_ingestion_attempts_job_id", "job_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ingestion_jobs.id", ondelete="CASCADE"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error_type: Mapped[str | None] = mapped_column(String(120))
    error_message: Mapped[str | None] = mapped_column(Text)
    http_status: Mapped[int | None] = mapped_column(Integer)
    records_written: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    job = relationship("IngestionJob", back_populates="attempts")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<IngestionAttempt job_id={self.job_id} #{self.attempt_number} {self.status}>"


class ProviderStatus(Base):
    """Last observed health of a provider (optionally per dataset)."""

    __tablename__ = "provider_status"
    __table_args__ = (
        CheckConstraint(
            "status IN ('available', 'degraded', 'unavailable')",
            name="status_valid",
        ),
        UniqueConstraint("provider", "dataset_code", name="uq_provider_status_provider_dataset"),
        Index("ix_provider_status_provider", "provider"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_code: Mapped[str | None] = mapped_column(String(96))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict | None] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<ProviderStatus {self.provider} {self.status}>"
