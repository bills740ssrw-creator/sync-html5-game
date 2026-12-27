"""Coverage tracking.

Coverage is **dataset-specific**: NASA POWER being available for a location and
period says nothing about Sentinel-2 or FIRMS for the same location. Every
table here therefore carries a `dataset_id` (or an explicit provider key) and
never infers availability from another source.

See docs/adr/0011-observation-coverage-schema.md.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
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


class SpatialCoverage(Base):
    """Area over which a dataset claims usable coverage."""

    __tablename__ = "spatial_coverage"
    __table_args__ = (
        CheckConstraint("status IN ('available', 'partial', 'unavailable')", name="status_valid"),
        Index("ix_spatial_coverage_dataset_id", "dataset_id"),
        Index("ix_spatial_coverage_geometry", "geometry", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    # NULL = the claim applies to the whole dataset rather than one variable.
    variable: Mapped[str | None] = mapped_column(String(64))
    geometry: Mapped[Geometry] = mapped_column(
        Geometry("POLYGON", srid=4326, spatial_index=False), nullable=False
    )
    # Fraction of the area actually observed (e.g. after cloud masking).
    coverage_ratio: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    dataset = relationship("Dataset")


class TemporalCoverage(Base):
    """Time window a dataset covers, and how complete that window is."""

    __tablename__ = "temporal_coverage"
    __table_args__ = (
        CheckConstraint(
            "status IN ('complete', 'gappy', 'delayed', 'not_applicable')",
            name="status_valid",
        ),
        Index("ix_temporal_coverage_dataset_id", "dataset_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    variable: Mapped[str | None] = mapped_column(String(64))
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expected_interval_s: Mapped[int | None] = mapped_column(Integer)
    actual_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    expected_count: Mapped[int | None] = mapped_column(Integer)
    # Publication-to-ingestion latency observed for this window.
    latency_s: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    dataset = relationship("Dataset")


class ProviderAvailability(Base):
    """Whether a provider is currently serving a given dataset."""

    __tablename__ = "provider_availability"
    __table_args__ = (
        CheckConstraint(
            "status IN ('available', 'degraded', 'unavailable')",
            name="status_valid",
        ),
        Index("ix_provider_availability_dataset_id", "dataset_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)

    dataset = relationship("Dataset")


class AcquisitionStatus(Base):
    """State of one acquisition (scene/product) from a provider."""

    __tablename__ = "acquisition_status"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'acquired', 'failed', 'skipped')",
            name="status_valid",
        ),
        UniqueConstraint(
            "dataset_id", "provider_product_id", name="uq_acquisition_status_dataset_product"
        ),
        Index("ix_acquisition_status_dataset_id", "dataset_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    provider_product_id: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    detail: Mapped[str | None] = mapped_column(Text)

    dataset = relationship("Dataset")


class DataFreshness(Base):
    """How recent the newest observation of a dataset/variable is."""

    __tablename__ = "data_freshness"
    __table_args__ = (
        CheckConstraint("status IN ('fresh', 'stale', 'unknown')", name="status_valid"),
        UniqueConstraint("dataset_id", "variable", name="uq_data_freshness_dataset_variable"),
        Index("ix_data_freshness_dataset_id", "dataset_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    variable: Mapped[str] = mapped_column(String(64), nullable=False)
    latest_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    latest_ingested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    dataset = relationship("Dataset")


class QualityInformation(Base):
    """Aggregated quality information for a dataset/variable."""

    __tablename__ = "quality_information"
    __table_args__ = (
        UniqueConstraint(
            "dataset_id", "variable", "quality_flag", name="uq_quality_information_dataset_var_flag"
        ),
        Index("ix_quality_information_dataset_id", "dataset_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    variable: Mapped[str] = mapped_column(String(64), nullable=False)
    quality_flag: Mapped[str] = mapped_column(String(64), nullable=False)
    count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    details: Mapped[dict | None] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    dataset = relationship("Dataset")
