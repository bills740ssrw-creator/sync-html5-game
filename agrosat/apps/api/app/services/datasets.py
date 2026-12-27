"""Dataset, observation and coverage services.

Observations of a private field are only ever visible to the owner of that
field. Observations without a field (regional grids, for example) carry no
private farm data and are visible to every authenticated user.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.models.coverage import DataFreshness, SpatialCoverage, TemporalCoverage
from app.db.models.dataset import Dataset
from app.db.models.observation import Observation
from app.db.repositories.datasets import (
    CoverageRepository,
    DatasetRepository,
    ObservationRepository,
)
from app.services.pagination import Page


class DatasetService:
    """Read and maintain the dataset registry."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._datasets = DatasetRepository(session)

    def list(
        self,
        *,
        provider: str | None = None,
        enabled_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> Page[Dataset]:
        """Return one page of the dataset registry."""
        items = self._datasets.list(
            provider=provider, enabled_only=enabled_only, limit=limit, offset=offset
        )
        total = self._datasets.count(provider=provider, enabled_only=enabled_only)
        return Page(items=items, total=total, limit=limit, offset=offset)

    def get(self, dataset_id: uuid.UUID) -> Dataset:
        """Return one dataset, or raise `NotFoundError`."""
        dataset = self._datasets.get(dataset_id)
        if dataset is None:
            raise NotFoundError("dataset not found")
        return dataset

    def get_by_code(self, dataset_code: str) -> Dataset | None:
        """Return the dataset with `dataset_code`, or None."""
        return self._datasets.get_by_code(dataset_code)

    def ensure_registered(
        self,
        *,
        provider: str,
        dataset_code: str,
        name: str,
        description: str | None = None,
        temporal_resolution: str | None = None,
        spatial_resolution: float | None = None,
        units: dict[str, str] | None = None,
        documentation_url: str | None = None,
        license_information: str,
    ) -> Dataset:
        """Insert or refresh the registry entry of a provider dataset."""
        dataset = self._datasets.get_by_code(dataset_code)
        if dataset is None:
            dataset = Dataset(
                provider=provider,
                dataset_code=dataset_code,
                name=name,
                description=description,
                temporal_resolution=temporal_resolution,
                spatial_resolution=spatial_resolution,
                units=units,
                documentation_url=documentation_url,
                license_information=license_information,
            )
            self._datasets.add(dataset)
            self._session.flush()
            return dataset

        dataset.provider = provider
        dataset.name = name
        if description is not None:
            dataset.description = description
        if temporal_resolution is not None:
            dataset.temporal_resolution = temporal_resolution
        if spatial_resolution is not None:
            dataset.spatial_resolution = spatial_resolution
        if units is not None:
            dataset.units = units
        if documentation_url is not None:
            dataset.documentation_url = documentation_url
        dataset.license_information = license_information
        self._session.flush()
        return dataset


class ObservationService:
    """Read observations with ownership filtering."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._observations = ObservationRepository(session)

    def list(
        self,
        *,
        owner_id: uuid.UUID,
        dataset_id: uuid.UUID | None = None,
        field_id: uuid.UUID | None = None,
        variable: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Page[Observation]:
        """Return one page of the observations visible to the caller."""
        items = self._observations.list_for_owner(
            owner_id,
            dataset_id=dataset_id,
            field_id=field_id,
            variable=variable,
            start=start,
            end=end,
            limit=limit,
            offset=offset,
        )
        total = self._observations.count_for_owner(
            owner_id,
            dataset_id=dataset_id,
            field_id=field_id,
            variable=variable,
            start=start,
            end=end,
        )
        return Page(items=items, total=total, limit=limit, offset=offset)


class CoverageService:
    """Read dataset-specific coverage metadata."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._coverage = CoverageRepository(session)

    def spatial(
        self, *, dataset_id: uuid.UUID | None = None, limit: int = 50, offset: int = 0
    ) -> list[SpatialCoverage]:
        """Return spatial coverage rows."""
        return self._coverage.list_spatial(dataset_id=dataset_id, limit=limit, offset=offset)

    def temporal(
        self, *, dataset_id: uuid.UUID | None = None, limit: int = 50, offset: int = 0
    ) -> list[TemporalCoverage]:
        """Return temporal coverage rows."""
        return self._coverage.list_temporal(dataset_id=dataset_id, limit=limit, offset=offset)

    def freshness(
        self, *, dataset_id: uuid.UUID | None = None, limit: int = 50, offset: int = 0
    ) -> list[DataFreshness]:
        """Return data-freshness rows."""
        return self._coverage.list_freshness(dataset_id=dataset_id, limit=limit, offset=offset)
