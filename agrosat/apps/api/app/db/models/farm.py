"""Farms and fields.

A farm belongs to exactly one user; a field belongs to exactly one farm.
Ownership is enforced in the service layer (every read and write is filtered
by owner) and mirrored in the database by foreign keys with cascading deletes.

Geometry follows ADR-0009: WGS84 / EPSG:4326 only, and PostGIS stores X =
longitude, Y = latitude.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from geoalchemy2 import Geometry
from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.db.models.crop_cycle import CropCycle
    from app.db.models.fire import FireAlert
    from app.db.models.observation import Observation


class Farm(Base, TimestampMixin):
    """A named holding owned by one user."""

    __tablename__ = "farms"
    __table_args__ = (
        UniqueConstraint("owner_id", "name", name="uq_farms_owner_id_name"),
        Index("ix_farms_owner_id", "owner_id"),
        Index("ix_farms_location", "location", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160))
    # ISO 3166-1 alpha-2 country code, upper case.
    country_code: Mapped[str] = mapped_column(String(2))
    administrative_region: Mapped[str | None] = mapped_column(String(120))
    # Optional representative point for the farm.
    location: Mapped[Geometry | None] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=False), nullable=True
    )

    fields: Mapped[list[Field]] = relationship(
        "Field", back_populates="farm", cascade="all, delete-orphan"
    )
    fire_alerts: Mapped[list[FireAlert]] = relationship(
        "FireAlert", back_populates="farm", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Farm name={self.name!r} owner_id={self.owner_id}>"


class Field(Base, TimestampMixin):
    """A plot inside a farm, described by its boundary polygon."""

    __tablename__ = "fields"
    __table_args__ = (
        UniqueConstraint("farm_id", "name", name="uq_fields_farm_id_name"),
        Index("ix_fields_farm_id", "farm_id"),
        Index("ix_fields_boundary", "boundary", postgresql_using="gist"),
        Index("ix_fields_centroid", "centroid", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("farms.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160))
    # Polygon in EPSG:4326 (longitude, latitude order on the wire).
    boundary: Mapped[Geometry] = mapped_column(
        Geometry("POLYGON", srid=4326, spatial_index=False), nullable=False
    )
    # Area expressed in `area_unit` (hectares by default).
    area: Mapped[float] = mapped_column(nullable=False)
    area_unit: Mapped[str] = mapped_column(String(16), default="ha", server_default="ha")
    centroid: Mapped[Geometry] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=False), nullable=False
    )

    farm: Mapped[Farm] = relationship("Farm", back_populates="fields")
    crop_cycles: Mapped[list[CropCycle]] = relationship(
        "CropCycle", back_populates="field", cascade="all, delete-orphan"
    )
    observations: Mapped[list[Observation]] = relationship(
        "Observation", back_populates="field", cascade="all, delete-orphan"
    )
    fire_alerts: Mapped[list[FireAlert]] = relationship(
        "FireAlert", back_populates="field", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Field name={self.name!r} farm_id={self.farm_id}>"
