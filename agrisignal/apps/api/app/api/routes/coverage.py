"""Dataset coverage metadata endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.coverage import (
    CoverageResponse,
    DataFreshnessResponse,
    SpatialCoverageResponse,
    TemporalCoverageResponse,
)
from app.services.datasets import CoverageService, DatasetService

router = APIRouter(tags=["coverage"])


def _coverage_response(
    service: CoverageService,
    *,
    dataset_id: uuid.UUID | None,
) -> CoverageResponse:
    """Build the combined coverage response for one dataset selection."""
    return CoverageResponse(
        spatial=[
            SpatialCoverageResponse.model_validate(row)
            for row in service.spatial(dataset_id=dataset_id)
        ],
        temporal=[
            TemporalCoverageResponse.model_validate(row)
            for row in service.temporal(dataset_id=dataset_id)
        ],
        freshness=[
            DataFreshnessResponse.model_validate(row)
            for row in service.freshness(dataset_id=dataset_id)
        ],
    )


@router.get("/coverage", response_model=CoverageResponse)
def get_coverage(
    current_user: CurrentUser,
    session: DbSession,
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
) -> CoverageResponse:
    """Return coverage metadata for all datasets or one selected dataset."""
    return _coverage_response(CoverageService(session), dataset_id=dataset_id)


@router.get("/datasets/{dataset_id}/coverage", response_model=CoverageResponse)
def get_dataset_coverage(
    dataset_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> CoverageResponse:
    """Return coverage metadata for one registered dataset."""
    DatasetService(session).get(dataset_id=dataset_id)
    return _coverage_response(CoverageService(session), dataset_id=dataset_id)
