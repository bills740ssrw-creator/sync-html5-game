"""GeoPoint contract tests: WGS84 bounds must be enforced."""

import pytest
from pydantic import ValidationError

from shared_types.geo import GeoPoint


def test_accepts_valid_wgs84_point() -> None:
    point = GeoPoint(latitude=51.5074, longitude=-0.1278)
    assert point.latitude == pytest.approx(51.5074)
    assert point.longitude == pytest.approx(-0.1278)


def test_crs_is_always_wgs84() -> None:
    assert GeoPoint(latitude=0.0, longitude=0.0).crs == "EPSG:4326"


@pytest.mark.parametrize("latitude", [-90.1, 90.1, 91.0, -180.0])
def test_rejects_out_of_range_latitude(latitude: float) -> None:
    with pytest.raises(ValidationError):
        GeoPoint(latitude=latitude, longitude=0.0)


@pytest.mark.parametrize("longitude", [-180.1, 180.1, 270.0])
def test_rejects_out_of_range_longitude(longitude: float) -> None:
    with pytest.raises(ValidationError):
        GeoPoint(latitude=0.0, longitude=longitude)


def test_accepts_boundary_values() -> None:
    GeoPoint(latitude=-90.0, longitude=-180.0)
    GeoPoint(latitude=90.0, longitude=180.0)


def test_points_are_immutable() -> None:
    point = GeoPoint(latitude=10.0, longitude=20.0)
    with pytest.raises(ValidationError):
        point.latitude = 40.0  # type: ignore[misc]
