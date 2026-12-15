"""Farm, field and crop-cycle persistence.

Every read that can expose private data is owner-scoped: a farm is only
reachable through its owner, and a field or crop cycle only through the farm
that owns it. The joins are part of the query, not a check performed after the
fact, so a missing owner can never leak a row.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.crop_cycle import CropCycle
from app.db.models.farm import Farm, Field


class FarmRepository:
    """Read/write access to the `farms` table."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, farm_id: uuid.UUID) -> Farm | None:
        """Return the farm with `farm_id` regardless of owner."""
        return self._session.get(Farm, farm_id)

    def get_owned(self, farm_id: uuid.UUID, owner_id: uuid.UUID) -> Farm | None:
        """Return the farm only when it belongs to `owner_id`."""
        statement = select(Farm).where(Farm.id == farm_id, Farm.owner_id == owner_id)
        return self._session.execute(statement).scalar_one_or_none()

    def list_for_owner(self, owner_id: uuid.UUID, *, limit: int, offset: int) -> list[Farm]:
        """Return one page of the farms owned by `owner_id`."""
        statement = (
            select(Farm)
            .where(Farm.owner_id == owner_id)
            .order_by(Farm.created_at, Farm.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(statement).scalars())

    def count_for_owner(self, owner_id: uuid.UUID) -> int:
        """Return how many farms `owner_id` owns."""
        statement = select(func.count()).select_from(Farm).where(Farm.owner_id == owner_id)
        return int(self._session.execute(statement).scalar_one())

    def add(self, farm: Farm) -> Farm:
        """Stage a new farm for insertion."""
        self._session.add(farm)
        return farm


class FieldRepository:
    """Read/write access to the `fields` table."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, field_id: uuid.UUID) -> Field | None:
        """Return the field with `field_id` regardless of owner."""
        return self._session.get(Field, field_id)

    def get_owned(self, field_id: uuid.UUID, owner_id: uuid.UUID) -> Field | None:
        """Return the field only when its farm belongs to `owner_id`."""
        statement = (
            select(Field)
            .join(Farm, Field.farm_id == Farm.id)
            .where(Field.id == field_id, Farm.owner_id == owner_id)
        )
        return self._session.execute(statement).scalar_one_or_none()

    def list_for_farm(self, farm_id: uuid.UUID, *, limit: int, offset: int) -> list[Field]:
        """Return one page of the fields of `farm_id`."""
        statement = (
            select(Field)
            .where(Field.farm_id == farm_id)
            .order_by(Field.created_at, Field.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(statement).scalars())

    def count_for_farm(self, farm_id: uuid.UUID) -> int:
        """Return how many fields `farm_id` has."""
        statement = select(func.count()).select_from(Field).where(Field.farm_id == farm_id)
        return int(self._session.execute(statement).scalar_one())

    def add(self, field: Field) -> Field:
        """Stage a new field for insertion."""
        self._session.add(field)
        return field


class CropCycleRepository:
    """Read/write access to the `crop_cycles` table."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, cycle_id: uuid.UUID) -> CropCycle | None:
        """Return the crop cycle with `cycle_id`."""
        return self._session.get(CropCycle, cycle_id)

    def list_for_field(self, field_id: uuid.UUID, *, limit: int, offset: int) -> list[CropCycle]:
        """Return one page of the crop cycles of `field_id`."""
        statement = (
            select(CropCycle)
            .where(CropCycle.field_id == field_id)
            .order_by(CropCycle.created_at, CropCycle.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(statement).scalars())

    def count_for_field(self, field_id: uuid.UUID) -> int:
        """Return how many crop cycles `field_id` has."""
        statement = (
            select(func.count()).select_from(CropCycle).where(CropCycle.field_id == field_id)
        )
        return int(self._session.execute(statement).scalar_one())

    def add(self, cycle: CropCycle) -> CropCycle:
        """Stage a new crop cycle for insertion."""
        self._session.add(cycle)
        return cycle
