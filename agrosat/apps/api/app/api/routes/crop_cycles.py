"""Owner-scoped crop-cycle endpoints."""

import uuid

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession, Pagination
from app.schemas.common import PageResponse
from app.schemas.crop_cycle import CropCycleCreateRequest, CropCycleResponse
from app.services.farms import CropCycleService

router = APIRouter(tags=["crop-cycles"])


@router.post(
    "/fields/{field_id}/crop-cycles",
    status_code=status.HTTP_201_CREATED,
    response_model=CropCycleResponse,
)
def create_crop_cycle(
    field_id: uuid.UUID,
    body: CropCycleCreateRequest,
    current_user: CurrentUser,
    session: DbSession,
) -> CropCycleResponse:
    """Declare a crop cycle on one of the authenticated user's fields."""
    cycle = CropCycleService(session).create(
        field_id=field_id,
        owner_id=current_user.id,
        crop_code=body.crop_code,
        variety=body.variety,
        sowing_date=body.sowing_date,
        expected_harvest_date=body.expected_harvest_date,
        status=body.status,
    )
    return CropCycleResponse.model_validate(cycle)


@router.get("/fields/{field_id}/crop-cycles", response_model=PageResponse[CropCycleResponse])
def list_crop_cycles(
    field_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
    pagination: Pagination,
) -> PageResponse[CropCycleResponse]:
    """Return one page of the crop cycles on one of the user's fields."""
    limit, offset = pagination
    page = CropCycleService(session).list(
        field_id=field_id,
        owner_id=current_user.id,
        limit=limit,
        offset=offset,
    )
    return PageResponse[CropCycleResponse](
        items=[CropCycleResponse.model_validate(cycle) for cycle in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )
