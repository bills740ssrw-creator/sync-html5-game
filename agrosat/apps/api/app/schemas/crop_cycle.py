"""Crop-cycle request and response schemas."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CropCycleCreateRequest(BaseModel):
    """Payload for declaring a crop cycle on a field."""

    crop_code: str = Field(min_length=1, max_length=64)
    variety: str | None = Field(default=None, max_length=120)
    sowing_date: date | None = None
    expected_harvest_date: date | None = None
    status: str = Field(default="planned", min_length=1, max_length=24)


class CropCycleResponse(BaseModel):
    """Public representation of a crop cycle."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    field_id: UUID
    crop_code: str
    variety: str | None
    sowing_date: date | None
    expected_harvest_date: date | None
    status: str
    created_at: datetime
    updated_at: datetime
