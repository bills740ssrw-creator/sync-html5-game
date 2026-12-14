"""Geospatial primitives.

AgriSignal is globally distributed: all coordinates are WGS84 (EPSG:4326).
Latitude is degrees north in [-90, 90]; longitude is degrees east in
[-180, 180]. Any geolocated datum must carry an explicit CRS via these types
rather than bare floats.
"""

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
