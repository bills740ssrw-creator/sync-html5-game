"""Fire detection and fire alert persistence.

Every spatial query runs in PostGIS on WGS84 data (ADR-0009):

* the detection points are stored twice — as ``geometry`` and as ``geography`` —
  so that metre-based predicates such as ``ST_DWithin`` can use a GIST index;
* the distance from a detection to a field is the distance to the field
  *boundary* in metres, and exactly ``0`` when the detection lies inside the
  field polygon.

The distance is therefore "how far is the nearest detected fire pixel from my
field", never "how far is the fire from my crop".
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypeVar

from geoalchemy2 import Geography
from sqlalchemy import case, delete, func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select
from sqlalchemy.sql.elements import ColumnElement

from app.db.models.farm import Field
from app.db.models.fire import CONFIDENCE_LEVELS, FireAlert, FireAlertDetection, FireDetection

#: Metres per degree used to turn a bounding box into a search window.
METRES_PER_DEGREE_LATITUDE = 111_320.0

_SelectT = TypeVar("_SelectT", bound=Select[Any])


def confidence_levels_at_or_above(min_confidence: str) -> tuple[str, ...]:
    """Return the confidence levels that satisfy a minimum-confidence filter."""
    try:
        index = CONFIDENCE_LEVELS.index(min_confidence)
    except ValueError:
        return ()
    return CONFIDENCE_LEVELS[index:]


@dataclass(frozen=True)
class DetectionDistance:
    """A detection together with its distance to a field, in metres."""

    detection: FireDetection
    distance_m: float
    inside_field: bool


def _field_boundary_geography() -> ColumnElement[Any]:
    """SQL expression: the field boundary as a geography (metre-based)."""
    return Field.boundary.cast(Geography)


def _distance_expression() -> ColumnElement[float]:
    """SQL expression: distance in metres, zero inside the field."""
    distance = func.ST_Distance(_field_boundary_geography(), FireDetection.location_geog)
    inside = func.ST_Intersects(Field.boundary, FireDetection.location)
    return case((inside, 0.0), else_=distance)


class FireDetectionRepository:
    """Read/write access to the `fire_detections` table."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, detection_id: uuid.UUID) -> FireDetection | None:
        """Return the detection with `detection_id`, or None."""
        return self._session.get(FireDetection, detection_id)

    def get_by_idempotency_key(self, idempotency_key: str) -> FireDetection | None:
        """Return the detection with `idempotency_key`, or None."""
        statement = select(FireDetection).where(FireDetection.idempotency_key == idempotency_key)
        return self._session.execute(statement).scalar_one_or_none()

    def list_by_idempotency_keys(self, keys: Sequence[str]) -> list[FireDetection]:
        """Return every detection whose idempotency key is in `keys`."""
        if not keys:
            return []
        statement = select(FireDetection).where(FireDetection.idempotency_key.in_(list(keys)))
        return list(self._session.execute(statement).scalars())

    def add(self, detection: FireDetection) -> FireDetection:
        """Stage a new detection for insertion."""
        self._session.add(detection)
        return detection

    def add_all(self, detections: Sequence[FireDetection]) -> None:
        """Stage many detections for insertion."""
        self._session.add_all(list(detections))

    def list_detections(
        self,
        *,
        limit: int,
        offset: int,
        bbox: tuple[float, float, float, float] | None = None,
        product_code: str | None = None,
        min_confidence: str | None = None,
        acquired_after: datetime | None = None,
        acquired_before: datetime | None = None,
    ) -> list[FireDetection]:
        """Return one page of detections, newest first.

        `bbox` is a WGS84 box in longitude-first order:
        ``(west, south, east, north)``.
        """
        statement = select(FireDetection)
        statement = self._apply_filters(
            statement,
            bbox=bbox,
            product_code=product_code,
            min_confidence=min_confidence,
            acquired_after=acquired_after,
            acquired_before=acquired_before,
        )
        statement = (
            statement.order_by(FireDetection.acquired_at.desc(), FireDetection.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(statement).scalars())

    def count_detections(
        self,
        *,
        bbox: tuple[float, float, float, float] | None = None,
        product_code: str | None = None,
        min_confidence: str | None = None,
        acquired_after: datetime | None = None,
        acquired_before: datetime | None = None,
    ) -> int:
        """Return how many detections match the filters."""
        statement = select(func.count()).select_from(FireDetection)
        statement = self._apply_filters(
            statement,
            bbox=bbox,
            product_code=product_code,
            min_confidence=min_confidence,
            acquired_after=acquired_after,
            acquired_before=acquired_before,
        )
        return int(self._session.execute(statement).scalar_one())

    def list_near_field(
        self,
        *,
        field_id: uuid.UUID,
        radius_m: float,
        limit: int = 200,
        offset: int = 0,
        min_confidence: str | None = None,
        acquired_after: datetime | None = None,
        acquired_before: datetime | None = None,
    ) -> list[DetectionDistance]:
        """Return the detections within `radius_m` of the field boundary.

        The query joins the field so that PostGIS can use the GIST indexes on
        both the field boundary and the detection points.
        """
        statement = (
            select(FireDetection, _distance_expression().label("distance_m"))
            .join(Field, Field.id == field_id)
            .where(
                func.ST_DWithin(_field_boundary_geography(), FireDetection.location_geog, radius_m)
            )
        )
        if min_confidence is not None:
            statement = statement.where(
                FireDetection.confidence.in_(confidence_levels_at_or_above(min_confidence))
            )
        if acquired_after is not None:
            statement = statement.where(FireDetection.acquired_at >= acquired_after)
        if acquired_before is not None:
            statement = statement.where(FireDetection.acquired_at <= acquired_before)
        statement = (
            statement.order_by("distance_m", FireDetection.acquired_at.desc())
            .limit(limit)
            .offset(offset)
        )

        rows = self._session.execute(statement).all()
        return [
            DetectionDistance(
                detection=row[0],
                distance_m=float(row[1]),
                inside_field=float(row[1]) == 0.0,
            )
            for row in rows
        ]

    def count_near_fields(
        self,
        *,
        farm_id: uuid.UUID,
        radius_m: float,
        acquired_after: datetime | None = None,
        acquired_before: datetime | None = None,
    ) -> int:
        """Return the number of distinct detections near any field of a farm."""
        statement = (
            select(func.count(func.distinct(FireDetection.id)))
            .select_from(FireDetection)
            .join(Field, Field.farm_id == farm_id)
            .where(
                func.ST_DWithin(
                    _field_boundary_geography(), FireDetection.location_geog, radius_m
                )
            )
        )
        if acquired_after is not None:
            statement = statement.where(FireDetection.acquired_at >= acquired_after)
        if acquired_before is not None:
            statement = statement.where(FireDetection.acquired_at <= acquired_before)
        return int(self._session.execute(statement).scalar_one())

    def list_inside_field(
        self,
        *,
        field_id: uuid.UUID,
        limit: int = 200,
        offset: int = 0,
        acquired_after: datetime | None = None,
        acquired_before: datetime | None = None,
    ) -> list[FireDetection]:
        """Return the detections whose point lies inside the field polygon."""
        statement = (
            select(FireDetection)
            .join(Field, Field.id == field_id)
            .where(func.ST_Intersects(Field.boundary, FireDetection.location))
        )
        if acquired_after is not None:
            statement = statement.where(FireDetection.acquired_at >= acquired_after)
        if acquired_before is not None:
            statement = statement.where(FireDetection.acquired_at <= acquired_before)
        statement = statement.order_by(FireDetection.acquired_at.desc()).limit(limit).offset(offset)
        return list(self._session.execute(statement).scalars())

    @staticmethod
    def _apply_filters(
        statement: _SelectT,
        *,
        bbox: tuple[float, float, float, float] | None,
        product_code: str | None,
        min_confidence: str | None,
        acquired_after: datetime | None,
        acquired_before: datetime | None,
    ) -> _SelectT:
        """Apply the shared detection filters to a select statement."""
        if bbox is not None:
            west, south, east, north = bbox
            statement = statement.where(
                FireDetection.longitude >= west,
                FireDetection.longitude <= east,
                FireDetection.latitude >= south,
                FireDetection.latitude <= north,
            )
        if product_code is not None:
            statement = statement.where(FireDetection.product_code == product_code)
        if min_confidence is not None:
            statement = statement.where(
                FireDetection.confidence.in_(confidence_levels_at_or_above(min_confidence))
            )
        if acquired_after is not None:
            statement = statement.where(FireDetection.acquired_at >= acquired_after)
        if acquired_before is not None:
            statement = statement.where(FireDetection.acquired_at <= acquired_before)
        return statement


class FireAlertRepository:
    """Read/write access to the `fire_alerts` tables."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, alert_id: uuid.UUID) -> FireAlert | None:
        """Return the alert with `alert_id`, or None."""
        return self._session.get(FireAlert, alert_id)

    def get_by_idempotency_key(self, idempotency_key: str) -> FireAlert | None:
        """Return the alert with `idempotency_key`, or None."""
        statement = select(FireAlert).where(FireAlert.idempotency_key == idempotency_key)
        return self._session.execute(statement).scalar_one_or_none()

    def add(self, alert: FireAlert) -> FireAlert:
        """Stage a new alert for insertion."""
        self._session.add(alert)
        return alert

    def add_evidence(self, evidence: FireAlertDetection) -> FireAlertDetection:
        """Stage one detection-to-alert link."""
        self._session.add(evidence)
        return evidence

    def list_evidence(self, alert_id: uuid.UUID) -> list[FireAlertDetection]:
        """Return every detection that is already linked to `alert_id`."""
        statement = select(FireAlertDetection).where(FireAlertDetection.alert_id == alert_id)
        return list(self._session.execute(statement).scalars())

    def remove_evidence_except(
        self, alert_id: uuid.UUID, detection_ids: Sequence[uuid.UUID]
    ) -> None:
        """Delete the evidence links of `alert_id` outside `detection_ids`."""
        statement = delete(FireAlertDetection).where(FireAlertDetection.alert_id == alert_id)
        if detection_ids:
            statement = statement.where(
                FireAlertDetection.detection_id.not_in(list(detection_ids))
            )
        self._session.execute(statement)

    def list_for_owner(
        self,
        owner_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
        status: str | None = None,
    ) -> list[FireAlert]:
        """Return one page of the alerts of the farms owned by `owner_id`."""
        from app.db.models.farm import Farm

        statement = (
            select(FireAlert)
            .join(Farm, FireAlert.farm_id == Farm.id)
            .where(Farm.owner_id == owner_id)
        )
        if status is not None:
            statement = statement.where(FireAlert.status == status)
        statement = (
            statement.order_by(FireAlert.triggered_at.desc(), FireAlert.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(statement).scalars())

    def count_for_owner(self, owner_id: uuid.UUID, *, status: str | None = None) -> int:
        """Return how many alerts the farms of `owner_id` have."""
        from app.db.models.farm import Farm

        statement = (
            select(func.count())
            .select_from(FireAlert)
            .join(Farm, FireAlert.farm_id == Farm.id)
            .where(Farm.owner_id == owner_id)
        )
        if status is not None:
            statement = statement.where(FireAlert.status == status)
        return int(self._session.execute(statement).scalar_one())

    def list_for_farm(
        self,
        farm_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
        status: str | None = None,
    ) -> list[FireAlert]:
        """Return one page of the alerts of `farm_id`."""
        statement = select(FireAlert).where(FireAlert.farm_id == farm_id)
        if status is not None:
            statement = statement.where(FireAlert.status == status)
        statement = (
            statement.order_by(FireAlert.triggered_at.desc(), FireAlert.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(statement).scalars())

    def count_for_farm(self, farm_id: uuid.UUID, *, status: str | None = None) -> int:
        """Return how many alerts `farm_id` has."""
        statement = select(func.count()).select_from(FireAlert).where(FireAlert.farm_id == farm_id)
        if status is not None:
            statement = statement.where(FireAlert.status == status)
        return int(self._session.execute(statement).scalar_one())

    def list_expired_active(self, *, before: datetime) -> list[FireAlert]:
        """Return the active alerts whose expiry has passed."""
        statement = select(FireAlert).where(
            FireAlert.status == "active",
            FireAlert.expires_at <= before,
        )
        return list(self._session.execute(statement).scalars())
