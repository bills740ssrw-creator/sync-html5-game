"""Conversion of stored PostGIS geometries into typed coordinates.

GeoAlchemy2 returns hex EWKB for a geometry column that is read from
PostgreSQL, so the value cannot be parsed as WKT. These tests pin the
conversion that every read path depends on, including the axis order
(longitude first) and the explicit SRID.
"""

from __future__ import annotations

import pytest
from geoalchemy2 import WKBElement
from geoalchemy2.shape import from_shape
from shapely.geometry import Point, Polygon

from app.db.geometry import (
    point_from_geometry_value,
    polygon_ewkt_from_geometry_value,
    polygon_from_geometry_value,
)
from app.schemas.field import FieldResponse
from shared_types.geo import GeoPoint, from_postgis_ewkt

BOUNDARY = Polygon([(78.0, 20.0), (78.1, 20.0), (78.1, 20.1), (78.0, 20.1), (78.0, 20.0)])


def _point_element() -> WKBElement:
    """A POINT as PostgreSQL returns it: hex EWKB with the SRID flag."""
    return from_shape(Point(78.05, 20.05), srid=4326, extended=True)


def _polygon_element() -> WKBElement:
    """A POLYGON as PostgreSQL returns it: hex EWKB with the SRID flag."""
    return from_shape(BOUNDARY, srid=4326, extended=True)


def test_a_stored_point_is_not_wkt_text() -> None:
    """Guard the premise: the value read from PostGIS is hex, not EWKT."""
    element = _point_element()
    assert str(element).startswith("0101000020")
    with pytest.raises(ValueError):
        from_postgis_ewkt(str(element))


def test_point_conversion_keeps_longitude_first() -> None:
    """X is longitude and Y is latitude (ADR-0009)."""
    point = point_from_geometry_value(_point_element())
    assert point.longitude == pytest.approx(78.05)
    assert point.latitude == pytest.approx(20.05)


def test_polygon_conversion_keeps_longitude_first() -> None:
    """The first ring is the exterior ring and every position is lon/lat."""
    polygon = polygon_from_geometry_value(_polygon_element())
    assert polygon.exterior[0] == GeoPoint(latitude=20.0, longitude=78.0)
    assert polygon.exterior[-1] == polygon.exterior[0]
    assert polygon.holes == ()


def test_polygon_ewkt_carries_the_srid() -> None:
    """The stored geometry is handed on as EWKT with an explicit SRID."""
    ewkt = polygon_ewkt_from_geometry_value(_polygon_element())
    assert ewkt.startswith("SRID=4326;POLYGON (")
    assert "(78.0 20.0" in ewkt


def test_ewkt_text_is_still_accepted() -> None:
    """Values that are already EWKT text keep working."""
    point = point_from_geometry_value("SRID=4326;POINT (78.05 20.05)")
    assert point == GeoPoint(latitude=20.05, longitude=78.05)


def test_an_unsupported_value_is_rejected() -> None:
    """A value that is neither WKB nor EWKT is an error, not a silent zero."""
    with pytest.raises(ValueError):
        point_from_geometry_value(object())


def test_the_api_response_parses_a_stored_geometry() -> None:
    """A field response is built from the geometry as the database returns it."""
    import uuid
    from datetime import UTC, datetime

    response = FieldResponse(
        id=uuid.uuid4(),
        farm_id=uuid.uuid4(),
        name="field",
        boundary=_polygon_element(),
        area=1.5,
        area_unit="ha",
        centroid=_point_element(),
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    assert response.centroid.longitude == pytest.approx(78.05)
    assert response.centroid.latitude == pytest.approx(20.05)
    assert response.boundary.coordinates[0][0] == [78.0, 20.0]
