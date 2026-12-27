"""Crop cycles: one growing season on one field.

Deliberately free of agronomic constants. Base temperatures, stage lengths and
yield parameters are *not* stored here: they belong to the crop catalogue and
may only enter the codebase with a citation (AGENTS.md §3). A cycle records
what the user declared plus the operational status of the season.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.db.models.farm import Field

CYCLE_STATUSES = ("planned", "sown", "growing", "harvested", "failed", "cancelled")


class CropCycle(Base, TimestampMixin):
    """A declared crop season on a field."""

    __tablename__ = "crop_cycles"
    __table_args__ = (
        CheckConstraint(
            "status IN ('planned', 'sown', 'growing', 'harvested', 'failed', 'cancelled')",
            name="status_valid",
        ),
        CheckConstraint(
            "expected_harvest_date IS NULL OR sowing_date IS NULL "
            "OR expected_harvest_date >= sowing_date",
            name="dates_ordered",
        ),
        Index("ix_crop_cycles_field_id", "field_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    field_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fields.id", ondelete="CASCADE"), nullable=False
    )
    # Crop catalogue key (packages/crop_catalogue). Not a foreign key: the
    # catalogue is configuration data and is intentionally still empty.
    crop_code: Mapped[str] = mapped_column(String(64))
    variety: Mapped[str | None] = mapped_column(String(120))
    sowing_date: Mapped[date | None] = mapped_column(Date)
    expected_harvest_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(24), default="planned", server_default="planned")

    field: Mapped[Field] = relationship("Field", back_populates="crop_cycles")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<CropCycle crop_code={self.crop_code!r} status={self.status!r}>"
