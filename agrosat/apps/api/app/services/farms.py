"""Farm, field and crop-cycle services.

Ownership is enforced here: every read and write is filtered by the owner, so
a user can never reach another user's farm, field or crop cycle. Fields are
derived from the farm they belong to; crop cycles from the field.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import cast

from geoalchemy2 import Geometry
from shapely.geometry import Polygon
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.db.models.crop_cycle import CYCLE_STATUSES, CropCycle
from app.db.models.farm import Farm, Field
from app.db.repositories.farms import CropCycleRepository, FarmRepository, FieldRepository
from app.services.pagination import Page
from shared_types.geo import GeoPoint, GeoPolygon, to_postgis_ewkt, to_postgis_ewkt_polygon

MAX_NAME_LENGTH = 160


def _clean_name(name: str, *, field: str = "name") -> str:
    cleaned = name.strip()
    if not cleaned:
        raise ValidationError(f"{field} must not be empty")
    if len(cleaned) > MAX_NAME_LENGTH:
        raise ValidationError(f"{field} must be at most {MAX_NAME_LENGTH} characters long")
    return cleaned


def _clean_country_code(country_code: str) -> str:
    cleaned = country_code.strip().upper()
    if len(cleaned) != 2 or not cleaned.isalpha():
        raise ValidationError("country_code must be a two-letter ISO 3166-1 alpha-2 code")
    return cleaned


def polygon_centroid(polygon: GeoPolygon) -> GeoPoint:
    """Return the centroid of a WGS84 polygon.

    The centroid is derived server-side from the boundary so a client cannot
    submit a boundary and an inconsistent centroid.
    """
    exterior = [(point.longitude, point.latitude) for point in polygon.exterior]
    holes = [[(point.longitude, point.latitude) for point in hole] for hole in polygon.holes]
    geometry = Polygon(exterior, holes)
    if not geometry.is_valid:
        raise ValidationError("boundary polygon is not valid")
    if geometry.is_empty or geometry.area == 0:
        raise ValidationError("boundary polygon has zero area")
    centroid = geometry.centroid
    return GeoPoint(latitude=centroid.y, longitude=centroid.x)


class FarmService:
    """Create and manage the farms of one user."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._farms = FarmRepository(session)

    def create(
        self,
        *,
        owner_id: uuid.UUID,
        name: str,
        country_code: str,
        administrative_region: str | None = None,
        location: GeoPoint | None = None,
    ) -> Farm:
        """Create a farm owned by `owner_id`."""
        farm = Farm(
            owner_id=owner_id,
            name=_clean_name(name),
            country_code=_clean_country_code(country_code),
            administrative_region=(administrative_region or "").strip() or None,
            location=to_postgis_ewkt(location) if location else None,
        )
        self._farms.add(farm)
        self._session.commit()
        self._session.refresh(farm)
        return farm

    def list(self, *, owner_id: uuid.UUID, limit: int, offset: int) -> Page[Farm]:
        """Return one page of the caller's farms."""
        items = self._farms.list_for_owner(owner_id, limit=limit, offset=offset)
        total = self._farms.count_for_owner(owner_id)
        return Page(items=items, total=total, limit=limit, offset=offset)

    def get(self, *, farm_id: uuid.UUID, owner_id: uuid.UUID) -> Farm:
        """Return one of the caller's farms, or raise `NotFoundError`."""
        farm = self._farms.get_owned(farm_id, owner_id)
        if farm is None:
            raise NotFoundError("farm not found")
        return farm

    def update(
        self,
        *,
        farm_id: uuid.UUID,
        owner_id: uuid.UUID,
        name: str | None = None,
        country_code: str | None = None,
        administrative_region: str | None = None,
        location: GeoPoint | None = None,
    ) -> Farm:
        """Update the caller's farm."""
        farm = self.get(farm_id=farm_id, owner_id=owner_id)
        if name is not None:
            farm.name = _clean_name(name)
        if country_code is not None:
            farm.country_code = _clean_country_code(country_code)
        if administrative_region is not None:
            farm.administrative_region = administrative_region.strip() or None
        if location is not None:
            # GeoAlchemy2 binds an EWKT string directly; the cast documents that
            # the ORM attribute holds a geometry value.
            farm.location = cast(Geometry, to_postgis_ewkt(location))
        self._session.commit()
        self._session.refresh(farm)
        return farm

    def delete(self, *, farm_id: uuid.UUID, owner_id: uuid.UUID) -> None:
        """Delete the caller's farm (fields and observations cascade)."""
        farm = self.get(farm_id=farm_id, owner_id=owner_id)
        self._session.delete(farm)
        self._session.commit()


class FieldService:
    """Create and manage the fields of one farm."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._fields = FieldRepository(session)
        self._farms = FarmRepository(session)

    def create(
        self,
        *,
        farm_id: uuid.UUID,
        owner_id: uuid.UUID,
        name: str,
        boundary: GeoPolygon,
        area: float,
        area_unit: str = "ha",
    ) -> Field:
        """Create a field inside one of the caller's farms."""
        farm = self._farms.get_owned(farm_id, owner_id)
        if farm is None:
            raise NotFoundError("farm not found")
        if area <= 0:
            raise ValidationError("area must be greater than zero")
        unit = area_unit.strip() or "ha"
        centroid = polygon_centroid(boundary)

        field = Field(
            farm_id=farm_id,
            name=_clean_name(name),
            boundary=to_postgis_ewkt_polygon(boundary),
            area=float(area),
            area_unit=unit,
            centroid=to_postgis_ewkt(centroid),
        )
        self._fields.add(field)
        self._session.commit()
        self._session.refresh(field)
        return field

    def list(
        self, *, farm_id: uuid.UUID, owner_id: uuid.UUID, limit: int, offset: int
    ) -> Page[Field]:
        """Return one page of the fields of one of the caller's farms."""
        farm = self._farms.get_owned(farm_id, owner_id)
        if farm is None:
            raise NotFoundError("farm not found")
        items = self._fields.list_for_farm(farm_id, limit=limit, offset=offset)
        total = self._fields.count_for_farm(farm_id)
        return Page(items=items, total=total, limit=limit, offset=offset)

    def get(self, *, field_id: uuid.UUID, owner_id: uuid.UUID) -> Field:
        """Return one of the caller's fields, or raise `NotFoundError`."""
        field = self._fields.get_owned(field_id, owner_id)
        if field is None:
            raise NotFoundError("field not found")
        return field


class CropCycleService:
    """Create and list the crop cycles of one field."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._cycles = CropCycleRepository(session)
        self._fields = FieldRepository(session)

    def create(
        self,
        *,
        field_id: uuid.UUID,
        owner_id: uuid.UUID,
        crop_code: str,
        variety: str | None = None,
        sowing_date: date | None = None,
        expected_harvest_date: date | None = None,
        status: str = "planned",
    ) -> CropCycle:
        """Create a crop cycle on one of the caller's fields.

        Only the crop identity and the declared dates are stored: no agronomic
        constants are invented here (AGENTS.md §3).
        """
        field = self._fields.get_owned(field_id, owner_id)
        if field is None:
            raise NotFoundError("field not found")
        if status not in CYCLE_STATUSES:
            raise ValidationError(f"status must be one of {', '.join(CYCLE_STATUSES)}")
        if (
            sowing_date is not None
            and expected_harvest_date is not None
            and expected_harvest_date < sowing_date
        ):
            raise ValidationError("expected_harvest_date must not precede sowing_date")
        code = crop_code.strip()
        if not code:
            raise ValidationError("crop_code must not be empty")

        cycle = CropCycle(
            field_id=field_id,
            crop_code=code,
            variety=(variety or "").strip() or None,
            sowing_date=sowing_date,
            expected_harvest_date=expected_harvest_date,
            status=status,
        )
        self._cycles.add(cycle)
        self._session.commit()
        self._session.refresh(cycle)
        return cycle

    def list(
        self, *, field_id: uuid.UUID, owner_id: uuid.UUID, limit: int, offset: int
    ) -> Page[CropCycle]:
        """Return one page of the crop cycles of one of the caller's fields."""
        field = self._fields.get_owned(field_id, owner_id)
        if field is None:
            raise NotFoundError("field not found")
        items = self._cycles.list_for_field(field_id, limit=limit, offset=offset)
        total = self._cycles.count_for_field(field_id)
        return Page(items=items, total=total, limit=limit, offset=offset)
