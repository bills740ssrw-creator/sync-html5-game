"""ORM models.

Import every model module here so that `Base.metadata` is fully populated for
Alembic autogeneration and migrations.
"""

from app.db.models.coverage import (
    AcquisitionStatus,
    DataFreshness,
    ProviderAvailability,
    QualityInformation,
    SpatialCoverage,
    TemporalCoverage,
)
from app.db.models.crop import Crop
from app.db.models.crop_cycle import CropCycle
from app.db.models.dataset import Dataset
from app.db.models.farm import Farm, Field
from app.db.models.fire import FireAlert, FireAlertDetection, FireDetection
from app.db.models.ingestion import IngestionAttempt, IngestionJob, ProviderStatus
from app.db.models.observation import Observation, RasterAsset
from app.db.models.user import User

__all__ = [
    "AcquisitionStatus",
    "Crop",
    "CropCycle",
    "DataFreshness",
    "Dataset",
    "Farm",
    "Field",
    "FireAlert",
    "FireAlertDetection",
    "FireDetection",
    "IngestionAttempt",
    "IngestionJob",
    "Observation",
    "ProviderAvailability",
    "ProviderStatus",
    "QualityInformation",
    "RasterAsset",
    "SpatialCoverage",
    "TemporalCoverage",
    "User",
]
