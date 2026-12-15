"""Coordinate-order pinning tests (ADR-0009).

Axis-order swaps are silent failures: every value below stays individually
valid when swapped, so these tests exist purely to fail if the conversions
between named-field, PostGIS X-Y and GeoJSON [lon, lat] orderings ever change.
"""

import pytest

from shared_types.geo import (
    GeoPoint,
    from_geojson_position,
    from_postgis_ewkt,
    to_geojson_position,
    to_postgis_ewkt,
)

# A location whose |latitude| and |longitude| differ a lot, with opposite
# signs — a swap would still validate numerically but change the place.
LONDON = GeoPoint(latitude=51.5074, longitude=-0.1278)


def test_geojson_position_is_longitude_first() -> None:
    assert to_geojson_position(LONDON) == (-0.1278, 51.5074)


def test_from_geojson_position_reads_longitude_first() -> None:
    point = from_geojson_position([-0.1278, 51.5074])
    assert point.latitude == pytest.approx(51.5074)
    assert point.longitude == pytest.approx(-0.1278)


def test_from_geojson_position_accepts_altitude_and_ignores_it() -> None:
    point = from_geojson_position([-0.1278, 51.5074, 35.0])
    assert point.latitude == pytest.approx(51.5074)


def test_geojson_round_trip() -> None:
    assert from_geojson_position(to_geojson_position(LONDON)) == LONDON


def test_geojson_position_rejects_wrong_arity() -> None:
    with pytest.raises(ValueError, match="longitude"):
        from_geojson_position([-0.1278])
    with pytest.raises(ValueError, match="longitude"):
        from_geojson_position([])


def test_postgis_ewkt_is_x_y_longitude_latitude() -> None:
    assert to_postgis_ewkt(LONDON) == "SRID=4326;POINT (-0.1278 51.5074)"


def test_from_postgis_ewkt_reads_x_as_longitude() -> None:
    point = from_postgis_ewkt("POINT (-0.1278 51.5074)")
    assert point.latitude == pytest.approx(51.5074)
    assert point.longitude == pytest.approx(-0.1278)


def test_ewkt_round_trip_with_and_without_srid() -> None:
    assert from_postgis_ewkt(to_postgis_ewkt(LONDON)) == LONDON
    assert from_postgis_ewkt("POINT (13.405 52.52)") == GeoPoint(
        latitude=52.52, longitude=13.405
    )


def test_ewkt_rejects_other_srids() -> None:
    with pytest.raises(ValueError, match="EPSG:4326"):
        from_postgis_ewkt("SRID=3857;POINT (13.405 52.52)")


def test_ewkt_rejects_non_point_geometry() -> None:
    with pytest.raises(ValueError, match="not a WKT POINT"):
        from_postgis_ewkt("SRID=4326;LINESTRING (0 0, 1 1)")
