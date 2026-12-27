"""GeoJSON boundary types and ORM geometry conversion helpers.

GeoJSON uses longitude-first coordinates (RFC 7946). All parsing and
conversion is delegated to ``shared_types.geo`` so the API never constructs
coordinate strings by hand (ADR-0009).
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.geometry import point_from_geometry_value, polygon_from_geometry_value
from shared_types.geo import GeoPoint


class GeoJsonPolygon(BaseModel):
    """A GeoJSON Polygon in WGS84 / EPSG:4326."""

    model_config = ConfigDict(frozen=True)

    type: Literal["Polygon"] = "Polygon"
    coordinates: list[list[list[float]]] = Field(min_length=1)


def geo_point_from_geometry(value: Any) -> GeoPoint:
    """Convert a stored POINT geometry to the API's named coordinate type."""
    return point_from_geometry_value(value)


def geojson_polygon_from_geometry(value: Any) -> GeoJsonPolygon:
    """Convert a stored POLYGON geometry to a GeoJSON Polygon."""
    polygon = polygon_from_geometry_value(value)
    return GeoJsonPolygon(coordinates=polygon.to_geojson_coordinates())
