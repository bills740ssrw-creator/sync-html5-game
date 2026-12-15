"""Observations and raster assets.

`Observation` is the central fact table (ADR-0011). Three rules are enforced
by the database itself, not only by application code:

* a missing value must carry an explicit ``missing_data_reason`` — missing
  data is never represented as zero or as an absent row;
* a present value must carry a unit;
* every observation must carry provenance.

`RasterAsset` stores *metadata only*: the raster bytes live in the storage
backend (COG objects, ADR-0008), never inside PostgreSQL.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

OBSERVATION_TYPES = (
    "daily_mean",
    "daily_max",
    "daily_min",
    "daily_total",
    "monthly_mean",
    "monthly_total",
    "climatology_mean",
)


class Observation(Base):
    """One measured value (or one explicit absence) for one variable."""

    __tablename__ = "observations"
    __table_args__ = (
        CheckConstraint(
            "value IS NOT NULL OR missing_data_reason IS NOT NULL",
            name="value_or_missing_reason",
        ),
        CheckConstraint(
            "value IS NULL OR missing_data_reason IS NULL",
            name="reason_only_when_missing",
        ),
        CheckConstraint("value IS NULL OR unit IS NOT NULL", name="value_has_unit"),
        CheckConstraint("provenance IS NOT NULL", name="provenance_required"),
        Index("ix_observations_dataset_id", "dataset_id"),
        Index("ix_observations_field_id", "field_id"),
        Index("ix_observations_observed_at", "observed_at"),
        Index("ix_observations_dataset_variable_time", "dataset_id", "variable", "observed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="RESTRICT"), nullable=False
    )
    # NULL for observations that are not tied to a field (e.g. regional grids).
    field_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fields.id", ondelete="CASCADE"), nullable=True
    )
    # Deterministic natural key: makes re-ingestion idempotent (ADR-0010).
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    observation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    # Provider parameter identifier, e.g. "T2M".
    variable: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(24))
    # Start of the observation period (UTC). For daily data this is 00:00 UTC
    # of the observed day.
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # End of the observation period when the value covers an interval.
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When the provider published the value (NULL when the provider does not
    # expose a publication timestamp).
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # Spatial resolution of the source product, in degrees.
    spatial_resolution: Mapped[float | None] = mapped_column(Float)
    # Normalised and provider-native quality information.
    quality_flags: Mapped[dict | None] = mapped_column(JSONB)
    # Full provenance: provider, dataset, collection, query, retrieval time.
    provenance: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # Why the value is absent: "cloud", "no_data", "not_yet_available", ...
    missing_data_reason: Mapped[str | None] = mapped_column(String(64))

    dataset = relationship("Dataset")
    field = relationship("Field", back_populates="observations")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Observation {self.variable}={self.value!r} at {self.observed_at}>"


class RasterAsset(Base):
    """Metadata for a raster object held in a storage backend (never in the DB)."""

    __tablename__ = "raster_assets"
    __table_args__ = (
        UniqueConstraint(
            "storage_backend", "object_key", name="uq_raster_assets_storage_backend_object_key"
        ),
        CheckConstraint("crs = 'EPSG:4326'", name="crs_wgs84"),
        Index("ix_raster_assets_dataset_id", "dataset_id"),
        Index("ix_raster_assets_footprint", "footprint", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="RESTRICT"), nullable=False
    )
    # Stable key inside the storage backend, e.g. "power/2024/01/scene.tif".
    object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    storage_backend: Mapped[str] = mapped_column(String(32), nullable=False)
    file_format: Mapped[str] = mapped_column(String(16), default="COG", server_default="COG")
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int | None] = mapped_column(BigInteger)
    crs: Mapped[str] = mapped_column(String(16), default="EPSG:4326", server_default="EPSG:4326")
    resolution_x: Mapped[float | None] = mapped_column(Float)
    resolution_y: Mapped[float | None] = mapped_column(Float)
    footprint: Mapped[Geometry] = mapped_column(
        Geometry("POLYGON", srid=4326, spatial_index=False), nullable=False
    )
    acquired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSONB)

    dataset = relationship("Dataset")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<RasterAsset {self.storage_backend}:{self.object_key}>"
