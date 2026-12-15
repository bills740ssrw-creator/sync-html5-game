"""Dataset registry.

One row per external product AgriSignal can ingest (for example the NASA POWER
agricultural daily product). The registry carries the attribution and licence
information that must travel with every observation of that dataset, plus the
spatial/temporal resolution used to compare it against other datasets.

See docs/adr/0011-observation-coverage-schema.md.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Dataset(Base):
    """Catalogue entry describing one ingestible external dataset."""

    __tablename__ = "datasets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Organisation publishing the data, e.g. "NASA".
    provider: Mapped[str] = mapped_column(String(64), index=True)
    # Stable machine identifier used by ingestion code, e.g. "POWER_AG_DAILY".
    dataset_code: Mapped[str] = mapped_column(String(96), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    # Nominal resolution of the product in degrees (POWER) or metres (raster).
    spatial_resolution: Mapped[float | None] = mapped_column(Float)
    # "daily" | "hourly" | "monthly" | "climatology"
    temporal_resolution: Mapped[str | None] = mapped_column(String(32))
    # Parameter -> unit mapping as published by the provider.
    units: Mapped[dict | None] = mapped_column(JSONB)
    documentation_url: Mapped[str | None] = mapped_column(String(500))
    # Licence / usage terms identifier plus attribution string.
    license_information: Mapped[str] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Dataset {self.provider}/{self.dataset_code}>"
