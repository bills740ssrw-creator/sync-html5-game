"""Pinning tests for the polygon coordinate helpers (ADR-0009).

Every conversion between GeoJSON (longitude-first), Python (`latitude`,
`longitude`) and PostGIS WKT/EWKT (X = longitude, Y = latitude) goes through
`shared_types.geo`. These tests pin the axis order so a future refactor
cannot silently swap it.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from shared_types.geo import (
    GeoPoint,
    GeoPolygon,
    from_postgis_ewkt_polygon,
    polygon_from_geojson_coordinates,
    to_postgis_ewkt_polygon,
)

# A small square around Nagpur, India (the milestone's validation geography).
# GeoJSON order is longitude-first.
SQUARE = [
    [
        [78.0, 20.0],
        [78.1, 20.0],
        [78.1, 20.1],
        [78.0, 20.1],
        [78.0, 20.0],
    ]
]


def test_geojson_polygon_is_longitude_first() -> None:
    polygon = polygon_from_geojson_coordinates(SQUARE)
    first = polygon.exterior[0]
    assert first.longitude == 78.0
    assert first.latitude == 20.0


def test_polygon_to_ewkt_uses_x_y_longitude_latitude() -> None:
    polygon = polygon_from_geojson_coordinates(SQUARE)
    ewkt = to_postgis_ewkt_polygon(polygon)

    assert ewkt.startswith("SRID=4326;POLYGON ((")
    assert "(78.0 20.0" in ewkt
    # The latitude must never appear before the longitude.
    assert "20.0 78.0" not in ewkt


def test_ewkt_roundtrip_preserves_the_ring() -> None:
    polygon = polygon_from_geojson_coordinates(SQUARE)
    restored = from_postgis_ewkt_polygon(to_postgis_ewkt_polygon(polygon))

    assert restored.exterior == polygon.exterior
    assert restored.holes == polygon.holes


def test_ewkt_without_srid_is_read_as_4326() -> None:
    polygon = from_postgis_ewkt_polygon("POLYGON ((78.0 20.0, 78.1 20.0, 78.1 20.1, 78.0 20.0))")
    assert polygon.exterior[0] == GeoPoint(latitude=20.0, longitude=78.0)


def test_other_srid_is_rejected() -> None:
    with pytest.raises(ValueError, match="EPSG:4326"):
        from_postgis_ewkt_polygon("SRID=3857;POLYGON ((0 0, 1 0, 1 1, 0 0))")


def test_unclosed_ring_is_rejected() -> None:
    with pytest.raises(ValueError, match="closed"):
        polygon_from_geojson_coordinates([[[78.0, 20.0], [78.1, 20.0], [78.1, 20.1], [78.0, 20.1]]])


def test_too_short_ring_is_rejected() -> None:
    with pytest.raises(ValueError, match="four positions"):
        polygon_from_geojson_coordinates([[[78.0, 20.0], [78.0, 20.0]]])


def test_hole_is_preserved() -> None:
    hole = [
        [78.02, 20.02],
        [78.03, 20.02],
        [78.03, 20.03],
        [78.02, 20.03],
        [78.02, 20.02],
    ]
    polygon = polygon_from_geojson_coordinates([SQUARE[0], hole])

    assert len(polygon.holes) == 1
    assert polygon.holes[0][0].longitude == 78.02

    restored = from_postgis_ewkt_polygon(to_postgis_ewkt_polygon(polygon))
    assert restored.holes[0] == polygon.holes[0]


def test_geojson_coordinates_roundtrip() -> None:
    polygon = polygon_from_geojson_coordinates(SQUARE)
    assert polygon.to_geojson_coordinates() == SQUARE


def test_invalid_wkt_is_rejected() -> None:
    with pytest.raises(ValueError, match="not a WKT POLYGON"):
        from_postgis_ewkt_polygon("POINT (78 20)")


def test_geo_polygon_is_immutable() -> None:
    polygon = GeoPolygon(exterior=(GeoPoint(latitude=20.0, longitude=78.0),))
    # A frozen Pydantic model rejects attribute assignment with a validation error.
    with pytest.raises(ValidationError):
        polygon.exterior = ()
