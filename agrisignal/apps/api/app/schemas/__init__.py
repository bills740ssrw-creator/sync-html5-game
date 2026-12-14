"""Pydantic schemas forming the API contract layer (see docs/API.md)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Liveness payload: the process is up and able to serve."""

    status: Literal["ok"]
    app: str
    version: str
    time: datetime


class ReadinessComponent(BaseModel):
    """Status of one dependency the API needs to serve real work."""

    status: Literal["ok", "degraded", "not_configured"]
    detail: str | None = None


class ReadinessResponse(BaseModel):
    """Readiness payload: aggregate dependency status, never throws on outage."""

    status: Literal["ok", "degraded"]
    version: str
    components: dict[str, ReadinessComponent]
