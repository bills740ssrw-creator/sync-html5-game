"""Ingestion request and job-status endpoints."""

import uuid
from datetime import date

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.core.errors import ValidationError
from app.schemas.fire import FirmsIngestionRequest
from app.schemas.ingestion import (
    IngestionAttemptResponse,
    IngestionJobDetailResponse,
    IngestionJobResponse,
    PowerIngestionRequest,
)
from app.services.fires import FirmsIngestionService
from app.services.ingestion import IngestionService

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


@router.post("/power", status_code=status.HTTP_202_ACCEPTED, response_model=IngestionJobResponse)
def request_power_ingestion(
    body: PowerIngestionRequest,
    current_user: CurrentUser,
    session: DbSession,
) -> IngestionJobResponse:
    """Request NASA POWER daily data and enqueue the background ingestion task."""
    result = IngestionService(session).request_power_ingestion(
        user_id=current_user.id,
        field_id=body.field_id,
        start_date=body.start_date,
        end_date=body.end_date,
        parameters=tuple(body.parameters) if body.parameters else None,
    )

    # Identical requests reuse the existing job; only a newly created job is
    # enqueued so a duplicate request never repeats provider calls.
    if result.created:
        # Imported here because the worker imports API services; a module-level
        # import would create an API/worker circular import.
        from ingestion.tasks import ingest_power_daily

        ingest_power_daily(str(result.job.id))
    return IngestionJobResponse.model_validate(result.job)


@router.post("/firms", status_code=status.HTTP_202_ACCEPTED, response_model=IngestionJobResponse)
def request_firms_ingestion(
    body: FirmsIngestionRequest,
    current_user: CurrentUser,
    session: DbSession,
) -> IngestionJobResponse:
    """Request NASA FIRMS fire detections for the area around one field."""
    try:
        start_date = date.fromisoformat(body.start_date)
        end_date = date.fromisoformat(body.end_date)
    except ValueError as exc:
        raise ValidationError("start_date and end_date must use the YYYY-MM-DD format") from exc

    result = FirmsIngestionService(session).request_ingestion(
        user_id=current_user.id,
        field_id=body.field_id,
        start_date=start_date,
        end_date=end_date,
        product=body.product or get_settings().firms_default_product,
        radius_km=body.radius_km,
    )

    # Only a newly created job is enqueued; a reused job must not call the
    # provider again.
    if result.created:
        # Imported here because the worker imports API services; a module-level
        # import would create an API/worker circular import.
        from ingestion.tasks import ingest_firms_area

        ingest_firms_area(str(result.job.id))
    return IngestionJobResponse.model_validate(result.job)


@router.get("/jobs/{job_id}", response_model=IngestionJobDetailResponse)
def get_ingestion_job(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> IngestionJobDetailResponse:
    """Return one of the authenticated user's ingestion jobs and its attempts."""
    service = IngestionService(session)
    job = service.get_job(job_id=job_id, owner_id=current_user.id)
    job_response = IngestionJobResponse.model_validate(job)
    return IngestionJobDetailResponse(
        **job_response.model_dump(),
        attempts=[
            IngestionAttemptResponse.model_validate(attempt)
            for attempt in service.list_attempts(job.id)
        ],
    )
