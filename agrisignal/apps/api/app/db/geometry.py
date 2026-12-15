"""Conversion of stored PostGIS geometries into typed coordinates.

GeoAlchemy2 returns a ``WKBElement`` (hex EWKB) when a geometry column is read
from PostgreSQL — ``str(value)`` is **not** EWKT, so a value that was read from
the database cannot be parsed as WKT. Every read path converts the value
through this module: the WKB is decoded and the coordinates are handed to the
shared helpers, so the API and the worker always work with named
latitude/longitude values in WGS84 (ADR-0009).

Values that are already EWKT text are accepted as well, which keeps the
conversion usable for values that were just written and not reloaded.
"""

from __future__ import annotations

from typing import Any

import shapely.wkb
from shapely.geometry.base import BaseGeometry

from shared_types.geo import (
    GeoPoint,
    GeoPolygon,
    from_postgis_ewkt,
    from_postgis_ewkt_polygon,
    to_postgis_ewkt_polygon,
)

_EWKT_PREFIXES = ("SRID=", "POINT", "POLYGON", "MULTIPOLYGON")


def ewkt_text(value: Any) -> str | None:
    """Return the EWKT text of a geometry value, or ``None`` when it has none.

    A value read from PostGIS carries its WKB, not its EWKT; only values that
    are already text (or that expose an EWKT description) are returned here.
    """
    if isinstance(value, str):
        return value
    description = getattr(value, "desc", None)
    if isinstance(description, str) and description.upper().startswith(_EWKT_PREFIXES):
        return description
    return None


def _decode(value: Any) -> BaseGeometry:
    """Decode a stored geometry value into a Shapely geometry."""
    data = getattr(value, "data", None)
    if isinstance(data, (bytes, bytearray, memoryview)):
        return shapely.wkb.loads(bytes(data))
    if isinstance(data, str):
        return shapely.wkb.loads(bytes.fromhex(data))
    raise ValueError(f"unsupported geometry value: {type(value).__name__}")


def point_from_geometry_value(value: Any) -> GeoPoint:
    """Return the named coordinates of a stored POINT."""
    text = ewkt_text(value)
    if text is not None:
        return from_postgis_ewkt(text)
    geometry = _decode(value)
    if geometry.geom_type != "Point":
        raise ValueError(f"expected a POINT, got {geometry.geom_type}")
    return GeoPoint(latitude=geometry.y, longitude=geometry.x)


def polygon_from_geometry_value(value: Any) -> GeoPolygon:
    """Return the named coordinates of a stored POLYGON."""
    text = ewkt_text(value)
    if text is not None:
        return from_postgis_ewkt_polygon(text)
    geometry = _decode(value)
    if geometry.geom_type != "Polygon":
        raise ValueError(f"expected a POLYGON, got {geometry.geom_type}")
    exterior = tuple(
        GeoPoint(latitude=coordinates[1], longitude=coordinates[0])
        for coordinates in geometry.exterior.coords
    )
    holes = tuple(
        tuple(
            GeoPoint(latitude=coordinates[1], longitude=coordinates[0])
            for coordinates in ring.coords
        )
        for ring in geometry.interiors
    )
    return GeoPolygon(exterior=exterior, holes=holes)


def polygon_ewkt_from_geometry_value(value: Any) -> str:
    """Return the EWKT text of a stored POLYGON."""
    text = ewkt_text(value)
    if text is not None:
        return text
    return to_postgis_ewkt_polygon(polygon_from_geometry_value(value))
