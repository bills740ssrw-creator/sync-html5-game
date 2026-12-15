"""Owner-scoped field endpoints."""

import uuid

from fastapi import APIRouter, status
from pydantic import ValidationError as PydanticValidationError

from app.api.deps import CurrentUser, DbSession, Pagination
from app.core.errors import ValidationError
from app.schemas.common import PageResponse
from app.schemas.field import FieldCreateRequest, FieldResponse
from app.services.farms import FieldService
from shared_types.geo import polygon_from_geojson_coordinates

router = APIRouter(tags=["fields"])


@router.post(
    "/farms/{farm_id}/fields",
    status_code=status.HTTP_201_CREATED,
    response_model=FieldResponse,
)
def create_field(
    farm_id: uuid.UUID,
    body: FieldCreateRequest,
    current_user: CurrentUser,
    session: DbSession,
) -> FieldResponse:
    """Create a field inside one of the authenticated user's farms."""
    try:
        boundary = polygon_from_geojson_coordinates(body.boundary.coordinates)
    except (ValueError, PydanticValidationError) as exc:
        raise ValidationError("boundary must be a valid GeoJSON Polygon") from exc

    field = FieldService(session).create(
        farm_id=farm_id,
        owner_id=current_user.id,
        name=body.name,
        boundary=boundary,
        area=body.area,
        area_unit=body.area_unit,
    )
    return FieldResponse.model_validate(field)


@router.get("/farms/{farm_id}/fields", response_model=PageResponse[FieldResponse])
def list_fields(
    farm_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
    pagination: Pagination,
) -> PageResponse[FieldResponse]:
    """Return one page of the fields in one of the user's farms."""
    limit, offset = pagination
    page = FieldService(session).list(
        farm_id=farm_id,
        owner_id=current_user.id,
        limit=limit,
        offset=offset,
    )
    return PageResponse[FieldResponse](
        items=[FieldResponse.model_validate(field) for field in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/fields/{field_id}", response_model=FieldResponse)
def get_field(
    field_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> FieldResponse:
    """Return one of the authenticated user's fields."""
    field = FieldService(session).get(field_id=field_id, owner_id=current_user.id)
    return FieldResponse.model_validate(field)
