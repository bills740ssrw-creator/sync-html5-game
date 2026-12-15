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


_WKT_POLYGON = re.compile(
    r"^(?:SRID=(?P<srid>\d+);)?POLYGON\s*\((?P<body>.*)\)$",
    re.IGNORECASE | re.DOTALL,
)


class GeoPolygon(BaseModel):
    """A polygon on the WGS84 ellipsoid (EPSG:4326).

    The first ring is the exterior ring; any further rings are holes.
    """

    model_config = ConfigDict(frozen=True)

    exterior: tuple[GeoPoint, ...]
    holes: tuple[tuple[GeoPoint, ...], ...] = ()

    def to_geojson_coordinates(self) -> list[list[list[float]]]:
        """Return GeoJSON `Polygon` coordinates (longitude-first)."""
        rings = [self.exterior, *self.holes]
        return [[list(to_geojson_position(point)) for point in ring] for ring in rings]


def polygon_from_geojson_coordinates(
    coordinates: Sequence[Sequence[Sequence[float]]],
) -> GeoPolygon:
    """Build a GeoPolygon from GeoJSON `Polygon` coordinates (longitude-first)."""
    if not coordinates:
        raise ValueError("a polygon needs at least an exterior ring")
    rings: list[tuple[GeoPoint, ...]] = []
    for ring in coordinates:
        points = tuple(from_geojson_position(position) for position in ring)
        if len(points) < 4:
            raise ValueError("a polygon ring needs at least four positions")
        if points[0] != points[-1]:
            raise ValueError("a polygon ring must be closed")
        rings.append(points)
    return GeoPolygon(exterior=rings[0], holes=tuple(rings[1:]))


def to_postgis_ewkt_polygon(polygon: GeoPolygon) -> str:
    """Return polygon EWKT with X-Y = longitude-latitude order (PostGIS convention)."""
    rings = [polygon.exterior, *polygon.holes]
    body = ", ".join(
        "(" + ", ".join(f"{point.longitude} {point.latitude}" for point in ring) + ")"
        for ring in rings
    )
    return f"SRID=4326;POLYGON ({body})"


def _split_wkt_rings(body: str) -> list[str]:
    """Split the body of a WKT polygon into its individual rings."""
    rings: list[str] = []
    current: list[str] = []
    depth = 0
    for character in body:
        if character == "(":
            depth += 1
            if depth == 1:
                current = []
                continue
        elif character == ")":
            depth -= 1
            if depth == 0:
                rings.append("".join(current))
                continue
        if depth >= 1:
            current.append(character)
    return rings


def from_postgis_ewkt_polygon(ewkt: str) -> GeoPolygon:
    """Parse a polygon EWKT/WKT string in longitude-latitude order."""
    match = _WKT_POLYGON.match(ewkt.strip())
    if match is None:
        raise ValueError(f"not a WKT POLYGON: {ewkt!r}")
    srid = int(match.group("srid") or 4326)
    if srid != 4326:
        raise ValueError(f"only EPSG:4326 is supported; got SRID={srid}")
    rings: list[tuple[GeoPoint, ...]] = []
    for ring_text in _split_wkt_rings(match.group("body")):
        points: list[GeoPoint] = []
        for pair in ring_text.split(","):
            x_text, _, y_text = pair.strip().partition(" ")
            points.append(GeoPoint(latitude=float(y_text), longitude=float(x_text)))
        rings.append(tuple(points))
    if not rings:
        raise ValueError("polygon has no rings")
    return GeoPolygon(exterior=rings[0], holes=tuple(rings[1:]))
