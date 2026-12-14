"""API route aggregation. Every route is mounted under the v1 prefix."""

from fastapi import APIRouter

from app.api.routes import health

api_router = APIRouter()
api_router.include_router(health.router)
