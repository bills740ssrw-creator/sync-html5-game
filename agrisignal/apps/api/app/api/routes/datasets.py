"""Dataset registry endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession, Pagination
from app.schemas.common import PageResponse
from app.schemas.dataset import DatasetResponse
from app.services.datasets import DatasetService

router = APIRouter(prefix="/datasets", tags=["datasets"])


@router.get("", response_model=PageResponse[DatasetResponse])
def list_datasets(
    current_user: CurrentUser,
    session: DbSession,
    pagination: Pagination,
    provider: Annotated[str | None, Query(max_length=64)] = None,
) -> PageResponse[DatasetResponse]:
    """Return one page of the external dataset registry."""
    limit, offset = pagination
    page = DatasetService(session).list(
        provider=provider,
        limit=limit,
        offset=offset,
    )
    return PageResponse[DatasetResponse](
        items=[DatasetResponse.model_validate(dataset) for dataset in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/{dataset_id}", response_model=DatasetResponse)
def get_dataset(
    dataset_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> DatasetResponse:
    """Return one registered dataset."""
    dataset = DatasetService(session).get(dataset_id=dataset_id)
    return DatasetResponse.model_validate(dataset)
