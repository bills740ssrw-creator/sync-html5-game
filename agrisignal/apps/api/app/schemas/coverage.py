"""Coverage response schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from app.schemas.geo import GeoJsonPolygon, geojson_polygon_from_geometry


class SpatialCoverageResponse(BaseModel):
    """Spatial coverage claimed by one dataset."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    variable: str | None
    geometry: GeoJsonPolygon
    coverage_ratio: float | None
    status: str
    valid_from: datetime | None
    valid_to: datetime | None
    created_at: datetime

    @field_validator("geometry", mode="before")
    @classmethod
    def _parse_geometry(cls, value: Any) -> Any:
        if isinstance(value, GeoJsonPolygon):
            return value
        if isinstance(value, dict):
            return value
        return geojson_polygon_from_geometry(value)


class TemporalCoverageResponse(BaseModel):
    """Temporal coverage claimed by one dataset."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    variable: str | None
    start_at: datetime
    end_at: datetime
    expected_interval_s: int | None
    actual_count: int
    expected_count: int | None
    latency_s: int | None
    status: str
    created_at: datetime


class DataFreshnessResponse(BaseModel):
    """Freshness of the newest observation for one dataset variable."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    variable: str
    latest_observed_at: datetime | None
    latest_ingested_at: datetime | None
    status: str
    updated_at: datetime


class CoverageResponse(BaseModel):
    """All available coverage metadata for a dataset selection."""

    spatial: list[SpatialCoverageResponse]
    temporal: list[TemporalCoverageResponse]
    freshness: list[DataFreshnessResponse]
