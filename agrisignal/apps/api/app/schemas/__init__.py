"""Pydantic schemas forming the API contract layer (see docs/API.md)."""

from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.schemas.common import ErrorBody, ErrorResponse, PageResponse
from app.schemas.coverage import (
    CoverageResponse,
    DataFreshnessResponse,
    SpatialCoverageResponse,
    TemporalCoverageResponse,
)
from app.schemas.crop_cycle import CropCycleCreateRequest, CropCycleResponse
from app.schemas.dataset import DatasetResponse
from app.schemas.farm import FarmCreateRequest, FarmResponse, FarmUpdateRequest
from app.schemas.field import FieldCreateRequest, FieldResponse
from app.schemas.geo import GeoJsonPolygon
from app.schemas.health import HealthResponse, ReadinessComponent, ReadinessResponse
from app.schemas.ingestion import (
    IngestionAttemptResponse,
    IngestionJobDetailResponse,
    IngestionJobResponse,
    PowerIngestionRequest,
)
from app.schemas.observation import ObservationResponse

__all__ = [
    "CoverageResponse",
    "CropCycleCreateRequest",
    "CropCycleResponse",
    "DataFreshnessResponse",
    "DatasetResponse",
    "ErrorBody",
    "ErrorResponse",
    "FarmCreateRequest",
    "FarmResponse",
    "FarmUpdateRequest",
    "FieldCreateRequest",
    "FieldResponse",
    "GeoJsonPolygon",
    "HealthResponse",
    "IngestionAttemptResponse",
    "IngestionJobDetailResponse",
    "IngestionJobResponse",
    "LoginRequest",
    "ObservationResponse",
    "PageResponse",
    "PowerIngestionRequest",
    "ReadinessComponent",
    "ReadinessResponse",
    "RegisterRequest",
    "SpatialCoverageResponse",
    "TemporalCoverageResponse",
    "TokenResponse",
    "UserResponse",
]
