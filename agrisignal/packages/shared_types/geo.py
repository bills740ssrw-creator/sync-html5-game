"""Geospatial primitives.

AgriSignal is globally distributed: all coordinates are WGS84 (EPSG:4326).
Latitude is degrees north in [-90, 90]; longitude is degrees east in
[-180, 180]. Any geolocated datum must carry an explicit CRS via these types
rather than bare floats.

Axis order is a classic silent-failure source (ADR-0009): this module is the
single conversion point between the three orderings in play —

- Python/API:  named fields `latitude`, `longitude` (GeoPoint)
- PostGIS/WKT: X-Y = longitude latitude  (`POINT (lon lat)`)
- GeoJSON:     [longitude, latitude]     (RFC 7946 §3.1)

Never build WKT/GeoJSON coordinates by hand elsewhere.
"""

import re
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field


class GeoPoint(BaseModel):
    """A point on the WGS84 ellipsoid (EPSG:4326)."""

    model_config = ConfigDict(frozen=True)

    latitude: float = Field(ge=-90.0, le=90.0, description="Degrees north, WGS84.")
    longitude: float = Field(ge=-180.0, le=180.0, description="Degrees east, WGS84.")

    @property
    def crs(self) -> str:
        """Coordinate reference system of this point."""
        return "EPSG:4326"


def to_geojson_position(point: GeoPoint) -> tuple[float, float]:
    """Return a GeoJSON position `[longitude, latitude]` (RFC 7946 §3.1)."""
    return (point.longitude, point.latitude)


def from_geojson_position(position: Sequence[float]) -> GeoPoint:
    """Build a GeoPoint from a GeoJSON position `[longitude, latitude, (altitude)]`."""
    values = tuple(position)
    if len(values) not in (2, 3):
        raise ValueError(
            "GeoJSON position must be [longitude, latitude] or "
            f"[longitude, latitude, altitude]; got {len(values)} values"
        )
    return GeoPoint(latitude=float(values[1]), longitude=float(values[0]))


_WKT_POINT = re.compile(
    r"^(?:SRID=(?P<srid>\d+);)?POINT\s*\(\s*"
    r"(?P<x>-?\d+(?:\.\d+)?)\s+(?P<y>-?\d+(?:\.\d+)?)\s*\)$",
    re.IGNORECASE,
)


def to_postgis_ewkt(point: GeoPoint) -> str:
    """Return EWKT with X-Y = longitude-latitude order (PostGIS convention)."""
    return f"SRID=4326;POINT ({point.longitude} {point.latitude})"


def from_postgis_ewkt(ewkt: str) -> GeoPoint:
    """Parse a `POINT` EWKT/WKT string in longitude-latitude order."""
    match = _WKT_POINT.match(ewkt.strip())
    if match is None:
        raise ValueError(f"not a WKT POINT: {ewkt!r}")
    srid = int(match.group("srid") or 4326)
    if srid != 4326:
        raise ValueError(f"only EPSG:4326 is supported; got SRID={srid}")
    return GeoPoint(latitude=float(match.group("y")), longitude=float(match.group("x")))
