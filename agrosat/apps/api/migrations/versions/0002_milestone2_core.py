"""Milestone 2 core schema: identity, farms, datasets, observations, coverage.

Revision ID: 0002_milestone2_core
Revises: 0001_initial_core
Create Date: 2026-12-15

Implements the schema proposed in docs/adr/0011-observation-coverage-schema.md:

* identity (users) and ownership chain (farms -> fields -> crop_cycles),
* dataset registry, observations and raster-asset metadata,
* dataset-specific coverage tracking,
* ingestion job/attempt/provider-status tracking.

Design rules enforced here:

* WGS84 / EPSG:4326 only; PostGIS geometry columns carry an explicit SRID and
  are indexed with GIST.
* Missing observations are explicit: a NULL value requires a
  ``missing_data_reason`` and a present value requires a unit.
* Provenance is mandatory on every observation.
* Raster payloads are never stored in PostgreSQL — only object keys and
  checksums.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision: str = "0002_milestone2_core"
down_revision: str | None = "0001_initial_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID_PK = postgresql.UUID(as_uuid=True)


def _uuid_pk() -> sa.Column:
    return sa.Column("id", UUID_PK, nullable=False)


def upgrade() -> None:
    # --- identity ------------------------------------------------------------
    op.create_table(
        "users",
        _uuid_pk(),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("preferred_language", sa.String(length=16), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # --- farms and fields ----------------------------------------------------
    op.create_table(
        "farms",
        _uuid_pk(),
        sa.Column("owner_id", UUID_PK, nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("country_code", sa.String(length=2), nullable=False),
        sa.Column("administrative_region", sa.String(length=120), nullable=True),
        sa.Column(
            "location",
            Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_farms_owner_id_users", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_farms"),
        sa.UniqueConstraint("owner_id", "name", name="uq_farms_owner_id_name"),
    )
    op.create_index("ix_farms_owner_id", "farms", ["owner_id"])
    op.create_index("ix_farms_location", "farms", ["location"], postgresql_using="gist")

    op.create_table(
        "fields",
        _uuid_pk(),
        sa.Column("farm_id", UUID_PK, nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column(
            "boundary",
            Geometry(geometry_type="POLYGON", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("area", sa.Float(), nullable=False),
        sa.Column("area_unit", sa.String(length=16), server_default="ha", nullable=False),
        sa.Column(
            "centroid",
            Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"], ["farms.id"], name="fk_fields_farm_id_farms", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_fields"),
        sa.UniqueConstraint("farm_id", "name", name="uq_fields_farm_id_name"),
    )
    op.create_index("ix_fields_farm_id", "fields", ["farm_id"])
    op.create_index("ix_fields_boundary", "fields", ["boundary"], postgresql_using="gist")
    op.create_index("ix_fields_centroid", "fields", ["centroid"], postgresql_using="gist")

    op.create_table(
        "crop_cycles",
        _uuid_pk(),
        sa.Column("field_id", UUID_PK, nullable=False),
        sa.Column("crop_code", sa.String(length=64), nullable=False),
        sa.Column("variety", sa.String(length=120), nullable=True),
        sa.Column("sowing_date", sa.Date(), nullable=True),
        sa.Column("expected_harvest_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="planned", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('planned', 'sown', 'growing', 'harvested', 'failed', 'cancelled')",
            name="status_valid",
        ),
        sa.CheckConstraint(
            "expected_harvest_date IS NULL OR sowing_date IS NULL "
            "OR expected_harvest_date >= sowing_date",
            name="dates_ordered",
        ),
        sa.ForeignKeyConstraint(
            ["field_id"], ["fields.id"], name="fk_crop_cycles_field_id_fields", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_crop_cycles"),
    )
    op.create_index("ix_crop_cycles_field_id", "crop_cycles", ["field_id"])

    # --- dataset registry ----------------------------------------------------
    op.create_table(
        "datasets",
        _uuid_pk(),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("dataset_code", sa.String(length=96), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("spatial_resolution", sa.Float(), nullable=True),
        sa.Column("temporal_resolution", sa.String(length=32), nullable=True),
        sa.Column("units", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("documentation_url", sa.String(length=500), nullable=True),
        sa.Column("license_information", sa.String(length=255), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_datasets"),
    )
    op.create_index("ix_datasets_dataset_code", "datasets", ["dataset_code"], unique=True)
    op.create_index("ix_datasets_provider", "datasets", ["provider"])

    # --- observations --------------------------------------------------------
    op.create_table(
        "observations",
        _uuid_pk(),
        sa.Column("dataset_id", UUID_PK, nullable=False),
        sa.Column("field_id", UUID_PK, nullable=True),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("observation_type", sa.String(length=32), nullable=False),
        sa.Column("variable", sa.String(length=64), nullable=False),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(length=24), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("spatial_resolution", sa.Float(), nullable=True),
        sa.Column("quality_flags", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("missing_data_reason", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "value IS NOT NULL OR missing_data_reason IS NOT NULL",
            name="value_or_missing_reason",
        ),
        sa.CheckConstraint(
            "value IS NULL OR missing_data_reason IS NULL",
            name="reason_only_when_missing",
        ),
        sa.CheckConstraint("value IS NULL OR unit IS NOT NULL", name="value_has_unit"),
        sa.CheckConstraint("provenance IS NOT NULL", name="provenance_required"),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_observations_dataset_id_datasets",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["field_id"],
            ["fields.id"],
            name="fk_observations_field_id_fields",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_observations"),
        sa.UniqueConstraint("idempotency_key", name="uq_observations_idempotency_key"),
    )
    op.create_index("ix_observations_dataset_id", "observations", ["dataset_id"])
    op.create_index("ix_observations_field_id", "observations", ["field_id"])
    op.create_index("ix_observations_observed_at", "observations", ["observed_at"])
    op.create_index(
        "ix_observations_dataset_variable_time",
        "observations",
        ["dataset_id", "variable", "observed_at"],
    )

    # --- raster asset metadata (payloads live in the storage backend) ---------
    op.create_table(
        "raster_assets",
        _uuid_pk(),
        sa.Column("dataset_id", UUID_PK, nullable=False),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column("storage_backend", sa.String(length=32), nullable=False),
        sa.Column("file_format", sa.String(length=16), server_default="COG", nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.BigInteger(), nullable=True),
        sa.Column("crs", sa.String(length=16), server_default="EPSG:4326", nullable=False),
        sa.Column("resolution_x", sa.Float(), nullable=True),
        sa.Column("resolution_y", sa.Float(), nullable=True),
        sa.Column(
            "footprint",
            Geometry(geometry_type="POLYGON", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint("crs = 'EPSG:4326'", name="crs_wgs84"),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_raster_assets_dataset_id_datasets",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_raster_assets"),
        sa.UniqueConstraint(
            "storage_backend", "object_key", name="uq_raster_assets_storage_backend_object_key"
        ),
    )
    op.create_index("ix_raster_assets_dataset_id", "raster_assets", ["dataset_id"])
    op.create_index(
        "ix_raster_assets_footprint", "raster_assets", ["footprint"], postgresql_using="gist"
    )

    # --- coverage tracking (dataset-specific) --------------------------------
    op.create_table(
        "spatial_coverage",
        _uuid_pk(),
        sa.Column("dataset_id", UUID_PK, nullable=False),
        sa.Column("variable", sa.String(length=64), nullable=True),
        sa.Column(
            "geometry",
            Geometry(geometry_type="POLYGON", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("coverage_ratio", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('available', 'partial', 'unavailable')",
            name="status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_spatial_coverage_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_spatial_coverage"),
    )
    op.create_index("ix_spatial_coverage_dataset_id", "spatial_coverage", ["dataset_id"])
    op.create_index(
        "ix_spatial_coverage_geometry", "spatial_coverage", ["geometry"], postgresql_using="gist"
    )

    op.create_table(
        "temporal_coverage",
        _uuid_pk(),
        sa.Column("dataset_id", UUID_PK, nullable=False),
        sa.Column("variable", sa.String(length=64), nullable=True),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expected_interval_s", sa.Integer(), nullable=True),
        sa.Column("actual_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("expected_count", sa.Integer(), nullable=True),
        sa.Column("latency_s", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('complete', 'gappy', 'delayed', 'not_applicable')",
            name="status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_temporal_coverage_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_temporal_coverage"),
    )
    op.create_index("ix_temporal_coverage_dataset_id", "temporal_coverage", ["dataset_id"])

    op.create_table(
        "provider_availability",
        _uuid_pk(),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("dataset_id", UUID_PK, nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('available', 'degraded', 'unavailable')",
            name="status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_provider_availability_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_provider_availability"),
    )
    op.create_index("ix_provider_availability_dataset_id", "provider_availability", ["dataset_id"])
    op.create_index("ix_provider_availability_provider", "provider_availability", ["provider"])

    op.create_table(
        "acquisition_status",
        _uuid_pk(),
        sa.Column("dataset_id", UUID_PK, nullable=False),
        sa.Column("provider_product_id", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'acquired', 'failed', 'skipped')",
            name="status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_acquisition_status_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_acquisition_status"),
        sa.UniqueConstraint(
            "dataset_id", "provider_product_id", name="uq_acquisition_status_dataset_product"
        ),
    )
    op.create_index("ix_acquisition_status_dataset_id", "acquisition_status", ["dataset_id"])

    op.create_table(
        "data_freshness",
        _uuid_pk(),
        sa.Column("dataset_id", UUID_PK, nullable=False),
        sa.Column("variable", sa.String(length=64), nullable=False),
        sa.Column("latest_observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("latest_ingested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('fresh', 'stale', 'unknown')",
            name="status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_data_freshness_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_data_freshness"),
        sa.UniqueConstraint("dataset_id", "variable", name="uq_data_freshness_dataset_variable"),
    )
    op.create_index("ix_data_freshness_dataset_id", "data_freshness", ["dataset_id"])

    op.create_table(
        "quality_information",
        _uuid_pk(),
        sa.Column("dataset_id", UUID_PK, nullable=False),
        sa.Column("variable", sa.String(length=64), nullable=False),
        sa.Column("quality_flag", sa.String(length=64), nullable=False),
        sa.Column("count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_quality_information_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_quality_information"),
        sa.UniqueConstraint(
            "dataset_id", "variable", "quality_flag", name="uq_quality_information_dataset_var_flag"
        ),
    )
    op.create_index("ix_quality_information_dataset_id", "quality_information", ["dataset_id"])

    # --- ingestion tracking --------------------------------------------------
    op.create_table(
        "ingestion_jobs",
        _uuid_pk(),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("dataset_id", UUID_PK, nullable=True),
        sa.Column("job_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("field_id", UUID_PK, nullable=True),
        sa.Column("requested_by_user_id", UUID_PK, nullable=True),
        sa.Column("requested_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requested_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requested_parameters", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "requested_point",
            Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column(
            "requested_area",
            Geometry(geometry_type="POLYGON", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_detail", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'partial')",
            name="status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_ingestion_jobs_dataset_id_datasets",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["field_id"],
            ["fields.id"],
            name="fk_ingestion_jobs_field_id_fields",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_user_id"],
            ["users.id"],
            name="fk_ingestion_jobs_requested_by_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ingestion_jobs"),
        sa.UniqueConstraint("idempotency_key", name="uq_ingestion_jobs_idempotency_key"),
    )
    op.create_index("ix_ingestion_jobs_dataset_id", "ingestion_jobs", ["dataset_id"])
    op.create_index("ix_ingestion_jobs_field_id", "ingestion_jobs", ["field_id"])
    op.create_index("ix_ingestion_jobs_provider", "ingestion_jobs", ["provider"])
    op.create_index("ix_ingestion_jobs_status", "ingestion_jobs", ["status"])

    op.create_table(
        "ingestion_attempts",
        _uuid_pk(),
        sa.Column("job_id", UUID_PK, nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_type", sa.String(length=120), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("records_written", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["ingestion_jobs.id"],
            name="fk_ingestion_attempts_job_id_ingestion_jobs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ingestion_attempts"),
        sa.UniqueConstraint("job_id", "attempt_number", name="uq_ingestion_attempts_job_number"),
    )
    op.create_index("ix_ingestion_attempts_job_id", "ingestion_attempts", ["job_id"])

    op.create_table(
        "provider_status",
        _uuid_pk(),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("dataset_code", sa.String(length=96), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_failure_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('available', 'degraded', 'unavailable')",
            name="status_valid",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_provider_status"),
        sa.UniqueConstraint("provider", "dataset_code", name="uq_provider_status_provider_dataset"),
    )
    op.create_index("ix_provider_status_provider", "provider_status", ["provider"])


def downgrade() -> None:
    op.drop_index("ix_provider_status_provider", table_name="provider_status")
    op.drop_table("provider_status")

    op.drop_index("ix_ingestion_attempts_job_id", table_name="ingestion_attempts")
    op.drop_table("ingestion_attempts")

    for index in (
        "ix_ingestion_jobs_status",
        "ix_ingestion_jobs_provider",
        "ix_ingestion_jobs_field_id",
        "ix_ingestion_jobs_dataset_id",
    ):
        op.drop_index(index, table_name="ingestion_jobs")
    op.drop_table("ingestion_jobs")

    op.drop_index("ix_quality_information_dataset_id", table_name="quality_information")
    op.drop_table("quality_information")

    op.drop_index("ix_data_freshness_dataset_id", table_name="data_freshness")
    op.drop_table("data_freshness")

    op.drop_index("ix_acquisition_status_dataset_id", table_name="acquisition_status")
    op.drop_table("acquisition_status")

    op.drop_index("ix_provider_availability_provider", table_name="provider_availability")
    op.drop_index("ix_provider_availability_dataset_id", table_name="provider_availability")
    op.drop_table("provider_availability")

    op.drop_index("ix_temporal_coverage_dataset_id", table_name="temporal_coverage")
    op.drop_table("temporal_coverage")

    op.drop_index("ix_spatial_coverage_geometry", table_name="spatial_coverage")
    op.drop_index("ix_spatial_coverage_dataset_id", table_name="spatial_coverage")
    op.drop_table("spatial_coverage")

    op.drop_index("ix_raster_assets_footprint", table_name="raster_assets")
    op.drop_index("ix_raster_assets_dataset_id", table_name="raster_assets")
    op.drop_table("raster_assets")

    op.drop_index("ix_observations_dataset_variable_time", table_name="observations")
    op.drop_index("ix_observations_observed_at", table_name="observations")
    op.drop_index("ix_observations_field_id", table_name="observations")
    op.drop_index("ix_observations_dataset_id", table_name="observations")
    op.drop_table("observations")

    op.drop_index("ix_datasets_provider", table_name="datasets")
    op.drop_index("ix_datasets_dataset_code", table_name="datasets")
    op.drop_table("datasets")

    op.drop_index("ix_crop_cycles_field_id", table_name="crop_cycles")
    op.drop_table("crop_cycles")

    op.drop_index("ix_fields_centroid", table_name="fields")
    op.drop_index("ix_fields_boundary", table_name="fields")
    op.drop_index("ix_fields_farm_id", table_name="fields")
    op.drop_table("fields")

    op.drop_index("ix_farms_location", table_name="farms")
    op.drop_index("ix_farms_owner_id", table_name="farms")
    op.drop_table("farms")

    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
