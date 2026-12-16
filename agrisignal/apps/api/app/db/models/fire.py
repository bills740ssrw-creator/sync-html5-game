"""Fire detections and fire-proximity alerts.

A **fire detection** is a point where a satellite sensor classified a pixel as
fire. It is *not* a fire perimeter, not a burned-area polygon and not a
verified fire boundary: FIRMS reports the location of the pixel, and the
pixel is one to several hundred metres wide depending on the product. The
schema therefore stores a point plus the documented measurements and never
implies a polygon.

A **fire alert** is an AgriSignal statement about *proximity*: "a detection
with this confidence was observed this far from this field at this time".
It stores the evidence that produced it (the triggering detections, the
distance, the threshold and the age of the observation) so a user can always
check the claim against the source data.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from geoalchemy2 import Geography, Geometry
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

#: Normalised confidence levels. The provider value is kept verbatim in
#: `confidence_raw`; only this small vocabulary is used for filtering.
CONFIDENCE_LEVELS = ("low", "nominal", "high")

#: Lifecycle of a fire-proximity alert.
ALERT_STATUSES = ("active", "expired", "acknowledged")


class FireDetection(Base):
    """One FIRMS fire detection (a satellite pixel classified as fire)."""

    __tablename__ = "fire_detections"
    __table_args__ = (
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="latitude_range"),
        CheckConstraint("longitude >= -180 AND longitude <= 180", name="longitude_range"),
        CheckConstraint(
            "confidence IS NULL OR confidence IN ('low', 'nominal', 'high')",
            name="confidence_valid",
        ),
        CheckConstraint("frp IS NULL OR frp >= 0", name="frp_non_negative"),
        CheckConstraint("provenance IS NOT NULL", name="provenance_required"),
        UniqueConstraint("product_code", "source_id", name="uq_fire_detections_product_source"),
        Index("ix_fire_detections_dataset_id", "dataset_id"),
        Index("ix_fire_detections_acquired_at", "acquired_at"),
        Index("ix_fire_detections_confidence", "confidence"),
        Index("ix_fire_detections_product_code", "product_code"),
        Index("ix_fire_detections_location", "location", postgresql_using="gist"),
        Index("ix_fire_detections_location_geog", "location_geog", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="RESTRICT"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    # FIRMS product code, e.g. "VIIRS_SNPP_NRT".
    product_code: Mapped[str] = mapped_column(String(64), nullable=False)
    satellite: Mapped[str] = mapped_column(String(64), nullable=False)
    instrument: Mapped[str] = mapped_column(String(64), nullable=False)
    collection: Mapped[str] = mapped_column(String(64), nullable=False)

    # WGS84 point of the detection. `location_geog` is the same point in the
    # geography type, which lets PostGIS answer metre-based distance queries
    # with an index.
    location: Mapped[Geometry] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=False), nullable=False
    )
    location_geog: Mapped[Geography] = mapped_column(
        Geography("POINT", srid=4326, spatial_index=False), nullable=False
    )
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)

    # Provider acquisition time (UTC) and our ingestion time.
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Normalised and provider-native confidence.
    confidence: Mapped[str | None] = mapped_column(String(16))
    confidence_raw: Mapped[str | None] = mapped_column(String(32))
    # Documented measurements; NULL means the provider did not report them.
    brightness: Mapped[float | None] = mapped_column(Float)
    brightness_uncertainty: Mapped[float | None] = mapped_column(Float)
    frp: Mapped[float | None] = mapped_column(Float)
    version: Mapped[str | None] = mapped_column(String(16))
    day_night: Mapped[str | None] = mapped_column(String(8))

    # Stable provider-derived identifier and the deterministic natural key
    # that makes re-ingestion a no-op.
    source_id: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)

    # Native units of the measurements stored above.
    units: Mapped[dict | None] = mapped_column(JSONB)
    quality_flags: Mapped[dict | None] = mapped_column(JSONB)
    provenance: Mapped[dict] = mapped_column(JSONB, nullable=False)

    dataset = relationship("Dataset")
    alerts = relationship(
        "FireAlert", back_populates="nearest_detection", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (
            f"<FireDetection {self.product_code} {self.latitude},{self.longitude} "
            f"at {self.acquired_at}>"
        )


class FireAlert(Base):
    """A fire-proximity alert for one field (grouped per field and day)."""

    __tablename__ = "fire_alerts"
    __table_args__ = (
        CheckConstraint("distance_m >= 0", name="distance_non_negative"),
        CheckConstraint("threshold_m > 0", name="threshold_positive"),
        CheckConstraint("detection_age_hours >= 0", name="detection_age_non_negative"),
        CheckConstraint("detection_count >= 1", name="detection_count_positive"),
        CheckConstraint(
            "status IN ('active', 'expired', 'acknowledged')",
            name="status_valid",
        ),
        Index("ix_fire_alerts_field_id", "field_id"),
        Index("ix_fire_alerts_farm_id", "farm_id"),
        Index("ix_fire_alerts_status", "status"),
        Index("ix_fire_alerts_triggered_at", "triggered_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    field_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fields.id", ondelete="CASCADE"), nullable=False
    )
    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("farms.id", ondelete="CASCADE"), nullable=False
    )
    # The closest detection that triggered the alert.
    nearest_detection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fire_detections.id", ondelete="CASCADE"), nullable=False
    )

    alert_type: Mapped[str] = mapped_column(
        String(32), default="fire_proximity", server_default="fire_proximity", nullable=False
    )
    # Distance from the field boundary to the nearest detection, in metres.
    distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    threshold_m: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[str | None] = mapped_column(String(16))
    # Age of the triggering detection when the alert fired, in hours.
    detection_age_hours: Mapped[float] = mapped_column(Float, nullable=False)
    # How many detections triggered this alert.
    detection_count: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    status: Mapped[str] = mapped_column(
        String(16), default="active", server_default="active", nullable=False
    )

    # The UTC day window that was evaluated.
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # The evidence behind the alert: detections, distances, ages, confidence.
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # Deterministic natural key: one alert per field, window and threshold.
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)

    field = relationship("Field", back_populates="fire_alerts")
    farm = relationship("Farm", back_populates="fire_alerts")
    nearest_detection = relationship("FireDetection", back_populates="alerts")
    detections = relationship(
        "FireAlertDetection", back_populates="alert", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<FireAlert field={self.field_id} distance_m={self.distance_m:.0f}>"


class FireAlertDetection(Base):
    """One detection that triggered a fire alert."""

    __tablename__ = "fire_alert_detections"
    __table_args__ = (
        CheckConstraint("distance_m >= 0", name="distance_non_negative"),
        Index("ix_fire_alert_detections_detection_id", "detection_id"),
    )

    alert_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fire_alerts.id", ondelete="CASCADE"), primary_key=True
    )
    detection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fire_detections.id", ondelete="CASCADE"), primary_key=True
    )
    # Distance from the field boundary to this detection, in metres.
    distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    # Rank of this detection inside the alert (1 = closest).
    rank: Mapped[int] = mapped_column(Integer, default=1, server_default="1")

    alert = relationship("FireAlert", back_populates="detections")
    detection = relationship("FireDetection")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<FireAlertDetection alert={self.alert_id} detection={self.detection_id}>"
