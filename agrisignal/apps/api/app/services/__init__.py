"""Business logic.

Services own validation, ownership rules, provenance and transaction
boundaries. They never import FastAPI, and they never talk to external
services directly — provider I/O belongs to the worker adapters.
"""

from app.services.auth import AuthService
from app.services.datasets import CoverageService, DatasetService, ObservationService
from app.services.farms import CropCycleService, FarmService, FieldService
from app.services.ingestion import IngestionService
from app.services.pagination import Page

__all__ = [
    "AuthService",
    "CoverageService",
    "CropCycleService",
    "DatasetService",
    "FarmService",
    "FieldService",
    "IngestionService",
    "ObservationService",
    "Page",
]
