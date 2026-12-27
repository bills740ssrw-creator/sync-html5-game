"""Observation response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ObservationResponse(BaseModel):
    """Public representation of one observation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    field_id: UUID | None
    variable: str
    value: float | None
    unit: str | None
    observed_at: datetime
    period_end: datetime | None
    published_at: datetime | None
    ingested_at: datetime
    observation_type: str
    spatial_resolution: float | None
    quality_flags: dict | None
    provenance: dict
    missing_data_reason: str | None
