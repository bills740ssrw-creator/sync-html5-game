"""Health and readiness endpoints.

Liveness answers "is the process serving" and must never touch external
systems. Readiness reports each dependency's state and degrades gracefully:
an unreachable database yields HTTP 200 with a degraded payload, because the
response itself is the signal that operators alert on.
"""

import datetime as dt

from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import get_settings
from app.schemas import HealthResponse, ReadinessComponent, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=HealthResponse)
def liveness() -> HealthResponse:
    """Process liveness probe."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        version=settings.version,
        time=dt.datetime.now(dt.UTC),
    )


@router.get("/health/ready", response_model=ReadinessResponse)
def readiness() -> ReadinessResponse:
    """Dependency readiness probe: reports per-component status."""
    settings = get_settings()
    database = _check_database()
    return ReadinessResponse(
        status="ok" if database.status == "ok" else "degraded",
        version=settings.version,
        components={"database": database},
    )


def _check_database() -> ReadinessComponent:
    settings = get_settings()
    if not settings.database_url:
        return ReadinessComponent(
            status="not_configured",
            detail="AGRISIGNAL_DATABASE_URL is not set (see .env.example)",
        )
    try:
        from app.core.db import get_engine

        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
        return ReadinessComponent(
            status="degraded",
            detail=f"database unreachable: {type(exc).__name__}",
        )
    return ReadinessComponent(status="ok")
