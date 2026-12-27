"""Aggregate the versioned API route modules."""

from fastapi import APIRouter

from app.api.routes import (
    auth,
    coverage,
    crop_cycles,
    datasets,
    farms,
    fields,
    fires,
    health,
    ingestion,
    observations,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(farms.router)
api_router.include_router(fields.router)
api_router.include_router(crop_cycles.router)
api_router.include_router(datasets.router)
api_router.include_router(observations.router)
api_router.include_router(coverage.router)
api_router.include_router(fires.router)
api_router.include_router(ingestion.router)
