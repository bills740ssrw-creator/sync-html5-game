"""Owner-aware observation endpoints."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import AwareDatetime

from app.api.deps import CurrentUser, DbSession, Pagination
from app.schemas.common import PageResponse
from app.schemas.observation import ObservationResponse
from app.services.datasets import ObservationService
from app.services.farms import FieldService

router = APIRouter(tags=["observations"])


def _utc(value: AwareDatetime | None) -> datetime | None:
    """Normalise an aware query timestamp to UTC."""
    if value is None:
        return None
    return value.astimezone(UTC)


@router.get("/observations", response_model=PageResponse[ObservationResponse])
def list_observations(
    current_user: CurrentUser,
    session: DbSession,
    pagination: Pagination,
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    field_id: Annotated[uuid.UUID | None, Query()] = None,
    variable: Annotated[str | None, Query(max_length=64)] = None,
    start: Annotated[AwareDatetime | None, Query()] = None,
    end: Annotated[AwareDatetime | None, Query()] = None,
) -> PageResponse[ObservationResponse]:
    """Return one page of observations visible to the authenticated user."""
    limit, offset = pagination
    page = ObservationService(session).list(
        owner_id=current_user.id,
        dataset_id=dataset_id,
        field_id=field_id,
        variable=variable,
        start=_utc(start),
        end=_utc(end),
        limit=limit,
        offset=offset,
    )
    return PageResponse[ObservationResponse](
        items=[ObservationResponse.model_validate(observation) for observation in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/fields/{field_id}/observations", response_model=PageResponse[ObservationResponse])
def list_field_observations(
    field_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
    pagination: Pagination,
) -> PageResponse[ObservationResponse]:
    """Return one page of observations for one of the user's fields."""
    FieldService(session).get(field_id=field_id, owner_id=current_user.id)
    limit, offset = pagination
    page = ObservationService(session).list(
        owner_id=current_user.id,
        field_id=field_id,
        limit=limit,
        offset=offset,
    )
    return PageResponse[ObservationResponse](
        items=[ObservationResponse.model_validate(observation) for observation in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )
