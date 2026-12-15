"""Data-access repositories.

Repositories own SQLAlchemy queries and nothing else: no business rules, no
HTTP concerns. Services compose them and enforce ownership, validation and
provenance rules.
"""

from app.db.repositories.datasets import DatasetRepository, ObservationRepository
from app.db.repositories.farms import CropCycleRepository, FarmRepository, FieldRepository
from app.db.repositories.ingestion import IngestionRepository
from app.db.repositories.users import UserRepository

__all__ = [
    "CropCycleRepository",
    "DatasetRepository",
    "FarmRepository",
    "FieldRepository",
    "IngestionRepository",
    "ObservationRepository",
    "UserRepository",
]
