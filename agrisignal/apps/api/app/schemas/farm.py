"""Farm request and response schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.geo import geo_point_from_geometry
from shared_types.geo import GeoPoint


class FarmCreateRequest(BaseModel):
    """Payload for creating a farm."""

    name: str = Field(min_length=1, max_length=160)
    country_code: str = Field(pattern=r"^[A-Za-z]{2}$")
    administrative_region: str | None = Field(default=None, max_length=120)
    location: GeoPoint | None = None


class FarmUpdateRequest(BaseModel):
    """Payload for updating a farm; omitted fields are left unchanged."""

    name: str | None = Field(default=None, min_length=1, max_length=160)
    country_code: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    administrative_region: str | None = Field(default=None, max_length=120)
    location: GeoPoint | None = None


class FarmResponse(BaseModel):
    """Public representation of a farm."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    country_code: str
    administrative_region: str | None
    location: GeoPoint | None
    created_at: datetime
    updated_at: datetime

    @field_validator("location", mode="before")
    @classmethod
    def _parse_location(cls, value: Any) -> Any:
        if value is None or isinstance(value, (GeoPoint, dict)):
            return value
        return geo_point_from_geometry(value)
