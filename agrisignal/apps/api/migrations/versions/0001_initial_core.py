"""Initial core schema: PostGIS extension and crop reference table.

Revision ID: 0001_initial_core
Revises:
Create Date: 2026-12-13

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_core"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Platform-wide requirement: geospatial types (EPSG:4326 / WGS84).
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    op.create_table(
        "crops",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("slug", sa.String(length=80), nullable=False, unique=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("scientific_name", sa.String(length=160), nullable=True),
        sa.Column("category", sa.String(length=40), nullable=False, server_default="other"),
        sa.Column("gdd_base_temp_c", sa.Float(), nullable=True),
        sa.Column("provenance_notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_crops_slug", "crops", ["slug"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_crops_slug", table_name="crops")
    op.drop_table("crops")
    # The PostGIS extension is intentionally left in place on downgrade.
