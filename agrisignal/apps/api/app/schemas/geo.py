"""GeoJSON boundary types and ORM geometry conversion helpers.

GeoJSON uses longitude-first coordinates (RFC 7946). All parsing and
conversion is delegated to ``shared_types.geo`` so the API never constructs
coordinate strings by hand (ADR-0009).
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from shared_types.geo import (
    GeoPoint,
    from_postgis_ewkt,
    from_postgis_ewkt_polygon,
)


class GeoJsonPolygon(BaseModel):
    """A GeoJSON Polygon in WGS84 / EPSG:4326."""

    model_config = ConfigDict(frozen=True)

    type: Literal["Polygon"] = "Polygon"
    coordinates: list[list[list[float]]] = Field(min_length=1)


def geometry_ewkt(value: Any) -> str:
    """Return the EWKT representation of a SQLAlchemy geometry value."""
    description = getattr(value, "desc", None)
    if isinstance(description, str):
        return description
    if isinstance(value, str):
        return value
    text = str(value)
    if text.startswith(("SRID=", "POINT", "POLYGON")):
        return text
    raise ValueError("unsupported geometry value")


def geo_point_from_geometry(value: Any) -> GeoPoint:
    """Convert a stored POINT geometry to the API's named coordinate type."""
    return from_postgis_ewkt(geometry_ewkt(value))


def geojson_polygon_from_geometry(value: Any) -> GeoJsonPolygon:
    """Convert a stored POLYGON geometry to a GeoJSON Polygon."""
    polygon = from_postgis_ewkt_polygon(geometry_ewkt(value))
    return GeoJsonPolygon(coordinates=polygon.to_geojson_coordinates())
