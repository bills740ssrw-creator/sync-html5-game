"""Fire detection, proximity and alert endpoints.

Two kinds of read are offered:

* the **global** detection list and the detection detail. Detections are
  public scientific data, so any authenticated user may read them; the
  geographic query is bounded so that one request cannot ask for the whole
  planet at once.
* the **farm-related** reads (nearby detections, farm alerts). These are
  owner-scoped: a farm that belongs to somebody else is reported as "not
  found" so that its existence is not disclosed.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import AwareDatetime

from app.api.deps import CurrentUser, DbSession, Pagination
from app.core.errors import ValidationError
from app.schemas.common import PageResponse
from app.schemas.fire import (
    FireAlertResponse,
    FireDetectionDetailResponse,
    FireDetectionResponse,
    NearbyDetectionResponse,
)
from app.services.fires import FireAlertService, FireDetectionService

router = APIRouter(tags=["fires"])

#: Largest bounding box a single request may ask for (degrees).
MAX_BBOX_SPAN_DEGREES = 10.0

#: Largest radius a proximity query may use (kilometres).
MAX_RADIUS_KM = 500.0


def _utc(value: AwareDatetime | None) -> datetime | None:
    """Normalise an aware query timestamp to UTC."""
    if value is None:
        return None
    return value.astimezone(UTC)


def _bbox(
    west: float | None,
    south: float | None,
    east: float | None,
    north: float | None,
) -> tuple[float, float, float, float] | None:
    """Validate a bounding box query parameter set."""
    values = (west, south, east, north)
    if all(value is None for value in values):
        return None
    if any(value is None for value in values):
        raise ValidationError("bbox requires west, south, east and north")
    assert west is not None and south is not None and east is not None and north is not None
    if not (-180 <= west <= 180 and -180 <= east <= 180):
        raise ValidationError("bbox longitudes must be within [-180, 180]")
    if not (-90 <= south <= 90 and -90 <= north <= 90):
        raise ValidationError("bbox latitudes must be within [-90, 90]")
    if west >= east or south >= north:
        raise ValidationError("bbox requires west < east and south < north")
    if east - west > MAX_BBOX_SPAN_DEGREES or north - south > MAX_BBOX_SPAN_DEGREES:
        raise ValidationError(f"bbox spans at most {MAX_BBOX_SPAN_DEGREES} degrees per axis")
    return (west, south, east, north)


def _alert_payload(alert: object) -> FireAlertResponse:
    """Build the response payload of one alert."""
    response = FireAlertResponse.model_validate(alert)
    return response.model_copy(update={"distance_km": response.distance_m / 1000.0})


@router.get("/fires", response_model=PageResponse[FireDetectionResponse])
def list_fire_detections(
    current_user: CurrentUser,
    session: DbSession,
    pagination: Pagination,
    west: Annotated[float | None, Query(ge=-180, le=180)] = None,
    south: Annotated[float | None, Query(ge=-90, le=90)] = None,
    east: Annotated[float | None, Query(ge=-180, le=180)] = None,
    north: Annotated[float | None, Query(ge=-90, le=90)] = None,
    product: Annotated[str | None, Query(max_length=64)] = None,
    min_confidence: Annotated[str | None, Query(pattern="^(low|nominal|high)$")] = None,
    start: Annotated[AwareDatetime | None, Query()] = None,
    end: Annotated[AwareDatetime | None, Query()] = None,
) -> PageResponse[FireDetectionResponse]:
    """Return one page of fire detections within a bounded geographic query."""
    limit, offset = pagination
    detections, total = FireDetectionService(session).list_detections(
        limit=limit,
        offset=offset,
        bbox=_bbox(west, south, east, north),
        product_code=product,
        min_confidence=min_confidence,
        acquired_after=_utc(start),
        acquired_before=_utc(end),
    )
    return PageResponse[FireDetectionResponse](
        items=[FireDetectionResponse.model_validate(detection) for detection in detections],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/fires/{detection_id}", response_model=FireDetectionDetailResponse)
def get_fire_detection(
    detection_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> FireDetectionDetailResponse:
    """Return one fire detection with its provenance."""
    detection = FireDetectionService(session).get_detection(detection_id=detection_id)
    return FireDetectionDetailResponse.model_validate(detection)


@router.get("/farms/{farm_id}/fires", response_model=PageResponse[NearbyDetectionResponse])
def list_farm_nearby_detections(
    farm_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
    pagination: Pagination,
    radius_km: Annotated[float, Query(gt=0, le=MAX_RADIUS_KM)] = 25.0,
    start: Annotated[AwareDatetime | None, Query()] = None,
    end: Annotated[AwareDatetime | None, Query()] = None,
) -> PageResponse[NearbyDetectionResponse]:
    """Return the detections near the fields of one of the caller's farms."""
    limit, offset = pagination
    nearby = FireDetectionService(session).list_near_farm(
        farm_id=farm_id,
        owner_id=current_user.id,
        radius_m=radius_km * 1000.0,
        limit=limit + offset,
        acquired_after=_utc(start),
        acquired_before=_utc(end),
    )
    page = nearby[offset : offset + limit]
    return PageResponse[NearbyDetectionResponse](
        items=[
            NearbyDetectionResponse(
                detection=FireDetectionResponse.model_validate(item.detection),
                distance_m=item.distance_m,
                distance_km=item.distance_m / 1000.0,
                inside_field=item.inside_field,
            )
            for item in page
        ],
        total=len(nearby),
        limit=limit,
        offset=offset,
    )


@router.get("/fire-alerts", response_model=PageResponse[FireAlertResponse])
def list_fire_alerts(
    current_user: CurrentUser,
    session: DbSession,
    pagination: Pagination,
    status: Annotated[str | None, Query(pattern="^(active|expired|acknowledged)$")] = None,
) -> PageResponse[FireAlertResponse]:
    """Return one page of the fire-proximity alerts of the caller's farms."""
    limit, offset = pagination
    alerts, total = FireAlertService(session).list_for_owner(
        owner_id=current_user.id,
        limit=limit,
        offset=offset,
        status=status,
    )
    return PageResponse[FireAlertResponse](
        items=[_alert_payload(alert) for alert in alerts],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/farms/{farm_id}/fire-alerts", response_model=PageResponse[FireAlertResponse])
def list_farm_fire_alerts(
    farm_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
    pagination: Pagination,
    status: Annotated[str | None, Query(pattern="^(active|expired|acknowledged)$")] = None,
) -> PageResponse[FireAlertResponse]:
    """Return one page of the fire-proximity alerts of one of the caller's farms."""
    limit, offset = pagination
    alerts, total = FireAlertService(session).list_for_farm(
        farm_id=farm_id,
        owner_id=current_user.id,
        limit=limit,
        offset=offset,
        status=status,
    )
    return PageResponse[FireAlertResponse](
        items=[_alert_payload(alert) for alert in alerts],
        total=total,
        limit=limit,
        offset=offset,
    )
