"""Field request and response schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.geo import GeoJsonPolygon, geo_point_from_geometry, geojson_polygon_from_geometry
from shared_types.geo import GeoPoint


class FieldCreateRequest(BaseModel):
    """Payload for creating a field inside a farm."""

    name: str = Field(min_length=1, max_length=160)
    boundary: GeoJsonPolygon
    area: float = Field(gt=0)
    area_unit: str = Field(default="ha", min_length=1, max_length=16)


class FieldResponse(BaseModel):
    """Public representation of a field."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    farm_id: UUID
    name: str
    boundary: GeoJsonPolygon
    area: float
    area_unit: str
    centroid: GeoPoint
    created_at: datetime
    updated_at: datetime

    @field_validator("boundary", mode="before")
    @classmethod
    def _parse_boundary(cls, value: Any) -> Any:
        if isinstance(value, GeoJsonPolygon):
            return value
        if isinstance(value, dict):
            return value
        return geojson_polygon_from_geometry(value)

    @field_validator("centroid", mode="before")
    @classmethod
    def _parse_centroid(cls, value: Any) -> Any:
        if value is None or isinstance(value, (GeoPoint, dict)):
            return value
        return geo_point_from_geometry(value)
