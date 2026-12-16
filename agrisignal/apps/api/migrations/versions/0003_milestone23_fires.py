"""Milestone 2.3 schema: NASA FIRMS fire detections and fire-proximity alerts.

Revision ID: 0003_milestone23_fires
Revises: 0002_milestone2_core
Create Date: 2026-12-16

Adds the tables needed by the NASA FIRMS integration:

* ``fire_detections`` — one row per satellite pixel classified as fire. The
  location is a **point**, never a fire perimeter; the documented measurements
  (confidence, brightness, fire radiative power) are stored exactly as the
  provider delivered them, and provenance is mandatory.
* ``fire_alerts`` — one row per field, UTC day window and distance threshold.
  The alert stores its evidence (triggering detections, distance, age of the
  observation, confidence) so the proximity claim can always be checked.
* ``fire_alert_detections`` — every detection that triggered an alert.

Design rules:

* WGS84 / EPSG:4326 only. Every point is stored twice: as ``geometry`` (for
  the geometry operations and the GIST index) and as ``geography`` (so
  metre-based distance queries such as ``ST_DWithin`` can use an index).
* Missing measurements stay NULL — a missing fire radiative power is never
  written as zero.
* Re-ingestion is idempotent: ``idempotency_key`` and the
  ``(product_code, source_id)`` unique constraint prevent duplicates.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geography, Geometry
from sqlalchemy.dialects import postgresql

revision: str = "0003_milestone23_fires"
down_revision: str | None = "0002_milestone2_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID_PK = postgresql.UUID(as_uuid=True)


def _uuid_pk() -> sa.Column:
    return sa.Column("id", UUID_PK, nullable=False)


def upgrade() -> None:
    # --- fire detections -----------------------------------------------------
    op.create_table(
        "fire_detections",
        _uuid_pk(),
        sa.Column("dataset_id", UUID_PK, nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("product_code", sa.String(length=64), nullable=False),
        sa.Column("satellite", sa.String(length=64), nullable=False),
        sa.Column("instrument", sa.String(length=64), nullable=False),
        sa.Column("collection", sa.String(length=64), nullable=False),
        sa.Column(
            "location",
            Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column(
            "location_geog",
            Geography(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("confidence", sa.String(length=16), nullable=True),
        sa.Column("confidence_raw", sa.String(length=32), nullable=True),
        sa.Column("brightness", sa.Float(), nullable=True),
        sa.Column("brightness_uncertainty", sa.Float(), nullable=True),
        sa.Column("frp", sa.Float(), nullable=True),
        sa.Column("version", sa.String(length=16), nullable=True),
        sa.Column("day_night", sa.String(length=8), nullable=True),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("units", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("quality_flags", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint(
            "latitude >= -90 AND latitude <= 90",
            name="latitude_range",
        ),
        sa.CheckConstraint(
            "longitude >= -180 AND longitude <= 180",
            name="longitude_range",
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR confidence IN ('low', 'nominal', 'high')",
            name="confidence_valid",
        ),
        sa.CheckConstraint(
            "frp IS NULL OR frp >= 0",
            name="frp_non_negative",
        ),
        sa.CheckConstraint(
            "provenance IS NOT NULL",
            name="provenance_required",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_fire_detections_dataset_id_datasets",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_fire_detections"),
        sa.UniqueConstraint(
            "product_code",
            "source_id",
            name="uq_fire_detections_product_code_source_id",
        ),
        sa.UniqueConstraint(
            "idempotency_key",
            name="uq_fire_detections_idempotency_key",
        ),
    )
    op.create_index("ix_fire_detections_dataset_id", "fire_detections", ["dataset_id"])
    op.create_index("ix_fire_detections_acquired_at", "fire_detections", ["acquired_at"])
    op.create_index("ix_fire_detections_confidence", "fire_detections", ["confidence"])
    op.create_index("ix_fire_detections_product_code", "fire_detections", ["product_code"])
    op.create_index(
        "ix_fire_detections_location", "fire_detections", ["location"], postgresql_using="gist"
    )
    op.create_index(
        "ix_fire_detections_location_geog",
        "fire_detections",
        ["location_geog"],
        postgresql_using="gist",
    )

    # --- fire alerts ---------------------------------------------------------
    op.create_table(
        "fire_alerts",
        _uuid_pk(),
        sa.Column("field_id", UUID_PK, nullable=False),
        sa.Column("farm_id", UUID_PK, nullable=False),
        sa.Column("nearest_detection_id", UUID_PK, nullable=False),
        sa.Column(
            "alert_type",
            sa.String(length=32),
            server_default=sa.text("'fire_proximity'"),
            nullable=False,
        ),
        sa.Column("distance_m", sa.Float(), nullable=False),
        sa.Column("threshold_m", sa.Float(), nullable=False),
        sa.Column("confidence", sa.String(length=16), nullable=True),
        sa.Column("detection_age_hours", sa.Float(), nullable=False),
        sa.Column(
            "detection_count",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.CheckConstraint(
            "distance_m >= 0",
            name="distance_non_negative",
        ),
        sa.CheckConstraint(
            "threshold_m > 0",
            name="threshold_positive",
        ),
        sa.CheckConstraint(
            "detection_age_hours >= 0",
            name="detection_age_non_negative",
        ),
        sa.CheckConstraint(
            "detection_count >= 1",
            name="detection_count_positive",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'expired', 'acknowledged')",
            name="status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["field_id"],
            ["fields.id"],
            name="fk_fire_alerts_field_id_fields",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name="fk_fire_alerts_farm_id_farms",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["nearest_detection_id"],
            ["fire_detections.id"],
            name="fk_fire_alerts_nearest_detection_id_fire_detections",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_fire_alerts"),
        sa.UniqueConstraint(
            "idempotency_key",
            name="uq_fire_alerts_idempotency_key",
        ),
    )
    op.create_index("ix_fire_alerts_field_id", "fire_alerts", ["field_id"])
    op.create_index("ix_fire_alerts_farm_id", "fire_alerts", ["farm_id"])
    op.create_index("ix_fire_alerts_status", "fire_alerts", ["status"])
    op.create_index("ix_fire_alerts_triggered_at", "fire_alerts", ["triggered_at"])

    # --- alert evidence ------------------------------------------------------
    op.create_table(
        "fire_alert_detections",
        sa.Column("alert_id", UUID_PK, nullable=False),
        sa.Column("detection_id", UUID_PK, nullable=False),
        sa.Column("distance_m", sa.Float(), nullable=False),
        sa.Column("rank", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "distance_m >= 0",
            name="distance_non_negative",
        ),
        sa.ForeignKeyConstraint(
            ["alert_id"],
            ["fire_alerts.id"],
            name="fk_fire_alert_detections_alert_id_fire_alerts",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["detection_id"],
            ["fire_detections.id"],
            name="fk_fire_alert_detections_detection_id_fire_detections",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "alert_id",
            "detection_id",
            name="pk_fire_alert_detections",
        ),
    )
    op.create_index(
        "ix_fire_alert_detections_detection_id",
        "fire_alert_detections",
        ["detection_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_fire_alert_detections_detection_id",
        table_name="fire_alert_detections",
    )
    op.drop_table("fire_alert_detections")

    op.drop_index("ix_fire_alerts_triggered_at", table_name="fire_alerts")
    op.drop_index("ix_fire_alerts_status", table_name="fire_alerts")
    op.drop_index("ix_fire_alerts_farm_id", table_name="fire_alerts")
    op.drop_index("ix_fire_alerts_field_id", table_name="fire_alerts")
    op.drop_table("fire_alerts")

    op.drop_index("ix_fire_detections_location_geog", table_name="fire_detections")
    op.drop_index("ix_fire_detections_location", table_name="fire_detections")
    op.drop_index("ix_fire_detections_product_code", table_name="fire_detections")
    op.drop_index("ix_fire_detections_confidence", table_name="fire_detections")
    op.drop_index("ix_fire_detections_acquired_at", table_name="fire_detections")
    op.drop_index("ix_fire_detections_dataset_id", table_name="fire_detections")
    op.drop_table("fire_detections")
