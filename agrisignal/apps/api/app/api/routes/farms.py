"""Owner-scoped farm endpoints."""

import uuid

from fastapi import APIRouter, Response, status

from app.api.deps import CurrentUser, DbSession, Pagination
from app.schemas.common import PageResponse
from app.schemas.farm import FarmCreateRequest, FarmResponse, FarmUpdateRequest
from app.services.farms import FarmService

router = APIRouter(prefix="/farms", tags=["farms"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=FarmResponse)
def create_farm(
    body: FarmCreateRequest,
    current_user: CurrentUser,
    session: DbSession,
) -> FarmResponse:
    """Create a farm owned by the authenticated user."""
    farm = FarmService(session).create(
        owner_id=current_user.id,
        name=body.name,
        country_code=body.country_code,
        administrative_region=body.administrative_region,
        location=body.location,
    )
    return FarmResponse.model_validate(farm)


@router.get("", response_model=PageResponse[FarmResponse])
def list_farms(
    current_user: CurrentUser,
    session: DbSession,
    pagination: Pagination,
) -> PageResponse[FarmResponse]:
    """Return one page of the authenticated user's farms."""
    limit, offset = pagination
    page = FarmService(session).list(owner_id=current_user.id, limit=limit, offset=offset)
    return PageResponse[FarmResponse](
        items=[FarmResponse.model_validate(farm) for farm in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/{farm_id}", response_model=FarmResponse)
def get_farm(
    farm_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> FarmResponse:
    """Return one of the authenticated user's farms."""
    farm = FarmService(session).get(farm_id=farm_id, owner_id=current_user.id)
    return FarmResponse.model_validate(farm)


@router.patch("/{farm_id}", response_model=FarmResponse)
def update_farm(
    farm_id: uuid.UUID,
    body: FarmUpdateRequest,
    current_user: CurrentUser,
    session: DbSession,
) -> FarmResponse:
    """Update one of the authenticated user's farms."""
    farm = FarmService(session).update(
        farm_id=farm_id,
        owner_id=current_user.id,
        name=body.name,
        country_code=body.country_code,
        administrative_region=body.administrative_region,
        location=body.location,
    )
    return FarmResponse.model_validate(farm)


@router.delete(
    "/{farm_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_farm(
    farm_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> Response:
    """Delete one of the authenticated user's farms."""
    FarmService(session).delete(farm_id=farm_id, owner_id=current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
