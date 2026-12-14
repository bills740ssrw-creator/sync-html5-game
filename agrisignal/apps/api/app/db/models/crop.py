"""Crop reference model.

The crop catalogue is configuration data, not scientific output. Agronomic
parameters (thermal base temperatures, stage definitions, crop coefficients)
will be populated in later milestones exclusively from cited, verifiable
sources — see docs/AGRICULTURAL_MODELS.md. Columns that cannot yet be filled
honestly are nullable and stay empty until verified values exist.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Crop(Base):
    """A crop type supported by the platform."""

    __tablename__ = "crops"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Stable human-readable identifier, e.g. "maize" (see packages/crop_catalogue).
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    scientific_name: Mapped[str | None] = mapped_column(String(160))
    # One of the packages.crop_catalogue.CropCategory values.
    category: Mapped[str] = mapped_column(String(40), default="other")

    # --- Agronomic parameters (nullable until populated from cited sources) ---
    # Base temperature for growing-degree-day computation, degrees Celsius.
    gdd_base_temp_c: Mapped[float | None] = mapped_column(Float)
    # Free-form provenance notes: source, publication, retrieval date.
    provenance_notes: Mapped[str | None] = mapped_column(Text)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Crop slug={self.slug!r}>"
