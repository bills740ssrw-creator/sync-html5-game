"""Dataset, observation and coverage persistence."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import cast

from geoalchemy2 import Geometry
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.coverage import (
    DataFreshness,
    QualityInformation,
    SpatialCoverage,
    TemporalCoverage,
)
from app.db.models.dataset import Dataset
from app.db.models.farm import Farm, Field
from app.db.models.observation import Observation


class DatasetRepository:
    """Read/write access to the `datasets` table."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, dataset_id: uuid.UUID) -> Dataset | None:
        """Return the dataset with `dataset_id`, or None."""
        return self._session.get(Dataset, dataset_id)

    def get_by_code(self, dataset_code: str) -> Dataset | None:
        """Return the dataset with `dataset_code`, or None."""
        statement = select(Dataset).where(Dataset.dataset_code == dataset_code)
        return self._session.execute(statement).scalar_one_or_none()

    def list(
        self,
        *,
        provider: str | None = None,
        enabled_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Dataset]:
        """Return one page of the dataset registry."""
        statement = select(Dataset)
        if provider is not None:
            statement = statement.where(Dataset.provider == provider)
        if enabled_only:
            statement = statement.where(Dataset.enabled.is_(True))
        statement = statement.order_by(Dataset.dataset_code).limit(limit).offset(offset)
        return list(self._session.execute(statement).scalars())

    def count(self, *, provider: str | None = None, enabled_only: bool = False) -> int:
        """Return the number of datasets matching the filters."""
        statement = select(func.count()).select_from(Dataset)
        if provider is not None:
            statement = statement.where(Dataset.provider == provider)
        if enabled_only:
            statement = statement.where(Dataset.enabled.is_(True))
        return int(self._session.execute(statement).scalar_one())

    def add(self, dataset: Dataset) -> Dataset:
        """Stage a new dataset for insertion."""
        self._session.add(dataset)
        return dataset


class ObservationRepository:
    """Read/write access to the `observations` table."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def existing_idempotency_keys(self, keys: Sequence[str]) -> set[str]:
        """Return the subset of `keys` that is already stored."""
        if not keys:
            return set()
        statement = select(Observation.idempotency_key).where(Observation.idempotency_key.in_(keys))
        return set(self._session.execute(statement).scalars())

    def add_all(self, observations: Iterable[Observation]) -> None:
        """Stage several observations for insertion."""
        self._session.add_all(observations)

    def list_for_owner(
        self,
        owner_id: uuid.UUID,
        *,
        dataset_id: uuid.UUID | None = None,
        field_id: uuid.UUID | None = None,
        variable: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Observation]:
        """Return one page of observations visible to `owner_id`.

        Observations attached to a field are visible only to the owner of that
        field. Observations without a field (for example regional grids) are
        not private farm data and are visible to every authenticated user.
        """
        statement = select(Observation).outerjoin(Field, Observation.field_id == Field.id)
        statement = statement.outerjoin(Farm, Field.farm_id == Farm.id)
        statement = statement.where((Observation.field_id.is_(None)) | (Farm.owner_id == owner_id))
        if dataset_id is not None:
            statement = statement.where(Observation.dataset_id == dataset_id)
        if field_id is not None:
            statement = statement.where(Observation.field_id == field_id)
        if variable is not None:
            statement = statement.where(Observation.variable == variable)
        if start is not None:
            statement = statement.where(Observation.observed_at >= start)
        if end is not None:
            statement = statement.where(Observation.observed_at <= end)
        statement = (
            statement.order_by(Observation.observed_at.desc(), Observation.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(statement).scalars())

    def count_for_owner(
        self,
        owner_id: uuid.UUID,
        *,
        dataset_id: uuid.UUID | None = None,
        field_id: uuid.UUID | None = None,
        variable: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> int:
        """Return how many observations are visible to `owner_id`."""
        statement = (
            select(func.count())
            .select_from(Observation)
            .outerjoin(Field, Observation.field_id == Field.id)
            .outerjoin(Farm, Field.farm_id == Farm.id)
        )
        statement = statement.where((Observation.field_id.is_(None)) | (Farm.owner_id == owner_id))
        if dataset_id is not None:
            statement = statement.where(Observation.dataset_id == dataset_id)
        if field_id is not None:
            statement = statement.where(Observation.field_id == field_id)
        if variable is not None:
            statement = statement.where(Observation.variable == variable)
        if start is not None:
            statement = statement.where(Observation.observed_at >= start)
        if end is not None:
            statement = statement.where(Observation.observed_at <= end)
        return int(self._session.execute(statement).scalar_one())


def merge_temporal_window(
    *,
    existing_start: datetime,
    existing_end: datetime,
    existing_status: str,
    existing_count: int,
    start_at: datetime,
    end_at: datetime,
    status: str,
    actual_count: int | None,
) -> tuple[datetime, datetime, str, int]:
    """Merge a per-ingestion window into the existing dataset-level window.

    Coverage is stored once per dataset, while ingestion runs per field. The
    merged window therefore spans the earliest start to the latest end, the
    stored observation count accumulates, and any gap between disjoint windows
    marks the dataset ``gappy`` instead of silently claiming continuity.
    Windows within one day of each other are contiguous for daily cadence.
    """
    contiguous = (
        start_at <= existing_end + timedelta(days=1)
        and end_at + timedelta(days=1) >= existing_start
    )
    if not contiguous or "gappy" in (existing_status, status):
        merged_status = "gappy"
    elif "delayed" in (existing_status, status):
        merged_status = "delayed"
    else:
        merged_status = status
    return (
        min(existing_start, start_at),
        max(existing_end, end_at),
        merged_status,
        existing_count + (actual_count or 0),
    )


def _latest_timestamp(
    existing: datetime | None, candidate: datetime | None
) -> datetime | None:
    """Keep the newer of two timestamps; never move freshness backwards."""
    if existing is None:
        return candidate
    if candidate is None:
        return existing
    return max(existing, candidate)


def _merge_spatial_status(existing: str, new: str) -> str:
    """Combine two coverage-claim statuses conservatively."""
    if "unavailable" in (existing, new):
        return "unavailable"
    if "partial" in (existing, new):
        return "partial"
    return new


class CoverageRepository:
    """Read/write access to the coverage tables."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert_spatial(
        self,
        *,
        dataset_id: uuid.UUID,
        geometry_ewkt: str,
        status: str,
        variable: str | None = None,
        coverage_ratio: float | None = None,
        valid_from: datetime | None = None,
        valid_to: datetime | None = None,
    ) -> SpatialCoverage:
        """Record a spatial coverage claim for a dataset/variable.

        One row is kept per distinct footprint: ingesting a second field adds
        its footprint instead of replacing the first, while re-ingesting the
        same footprint updates the existing row. Geometry comparison happens
        in PostGIS (``ST_Equals``), so axis order and normalisation match the
        stored geometry exactly.
        """
        matches = self._session.execute(
            select(SpatialCoverage).where(
                SpatialCoverage.dataset_id == dataset_id,
                SpatialCoverage.variable.is_(variable)
                if variable is None
                else SpatialCoverage.variable == variable,
                func.ST_Equals(
                    SpatialCoverage.geometry, func.ST_GeomFromEWKT(geometry_ewkt)
                ),
            )
        ).scalars()
        row = next(iter(matches), None)
        if row is None:
            row = SpatialCoverage(dataset_id=dataset_id, variable=variable)
            row.geometry = cast(Geometry, geometry_ewkt)
            row.status = status
            row.coverage_ratio = coverage_ratio
            row.valid_from = valid_from
            row.valid_to = valid_to
            self._session.add(row)
            return row
        row.status = _merge_spatial_status(row.status, status)
        if coverage_ratio is not None:
            row.coverage_ratio = coverage_ratio
        if valid_from is not None:
            row.valid_from = min(row.valid_from, valid_from) if row.valid_from else valid_from
        if valid_to is not None:
            row.valid_to = _latest_timestamp(row.valid_to, valid_to)
        return row

    def upsert_temporal(
        self,
        *,
        dataset_id: uuid.UUID,
        start_at: datetime,
        end_at: datetime,
        status: str,
        variable: str | None = None,
        expected_interval_s: int | None = None,
        actual_count: int | None = None,
        expected_count: int | None = None,
        latency_s: int | None = None,
    ) -> TemporalCoverage:
        """Merge one ingestion window into the dataset/variable coverage row."""
        statement = select(TemporalCoverage).where(
            TemporalCoverage.dataset_id == dataset_id,
            TemporalCoverage.variable.is_(variable)
            if variable is None
            else TemporalCoverage.variable == variable,
        )
        row = self._session.execute(statement).scalar_one_or_none()
        if row is None:
            row = TemporalCoverage(dataset_id=dataset_id, variable=variable)
            row.start_at = start_at
            row.end_at = end_at
            row.status = status
            row.expected_interval_s = expected_interval_s
            row.actual_count = actual_count if actual_count is not None else 0
            row.expected_count = expected_count
            row.latency_s = latency_s
            self._session.add(row)
            return row
        start, end, merged_status, count = merge_temporal_window(
            existing_start=row.start_at,
            existing_end=row.end_at,
            existing_status=row.status,
            existing_count=row.actual_count or 0,
            start_at=start_at,
            end_at=end_at,
            status=status,
            actual_count=actual_count,
        )
        row.start_at = start
        row.end_at = end
        row.status = merged_status
        row.actual_count = count
        if expected_interval_s is not None:
            row.expected_interval_s = expected_interval_s
        if expected_count is not None:
            row.expected_count = max(row.expected_count or 0, expected_count)
        if latency_s is not None:
            row.latency_s = latency_s
        return row

    def upsert_freshness(
        self,
        *,
        dataset_id: uuid.UUID,
        variable: str,
        latest_observed_at: datetime | None,
        latest_ingested_at: datetime | None,
        status: str,
    ) -> DataFreshness:
        """Insert or update the freshness row without moving timestamps backwards."""
        statement = select(DataFreshness).where(
            DataFreshness.dataset_id == dataset_id, DataFreshness.variable == variable
        )
        row = self._session.execute(statement).scalar_one_or_none()
        if row is None:
            row = DataFreshness(dataset_id=dataset_id, variable=variable)
            row.latest_observed_at = latest_observed_at
            row.latest_ingested_at = latest_ingested_at
            row.status = status
            self._session.add(row)
            return row
        row.latest_observed_at = _latest_timestamp(row.latest_observed_at, latest_observed_at)
        row.latest_ingested_at = _latest_timestamp(row.latest_ingested_at, latest_ingested_at)
        row.status = status
        return row

    def record_quality(
        self,
        *,
        dataset_id: uuid.UUID,
        variable: str,
        quality_flag: str,
        count: int,
        details: dict | None = None,
    ) -> QualityInformation:
        """Increment the counter of one quality flag for a dataset/variable."""
        statement = select(QualityInformation).where(
            QualityInformation.dataset_id == dataset_id,
            QualityInformation.variable == variable,
            QualityInformation.quality_flag == quality_flag,
        )
        row = self._session.execute(statement).scalar_one_or_none()
        if row is None:
            row = QualityInformation(
                dataset_id=dataset_id, variable=variable, quality_flag=quality_flag, count=0
            )
            self._session.add(row)
        row.count = row.count + count
        if details is not None:
            row.details = details
        return row

    def list_spatial(
        self, *, dataset_id: uuid.UUID | None = None, limit: int = 50, offset: int = 0
    ) -> list[SpatialCoverage]:
        """Return one page of spatial coverage rows."""
        statement = select(SpatialCoverage)
        if dataset_id is not None:
            statement = statement.where(SpatialCoverage.dataset_id == dataset_id)
        statement = (
            statement.order_by(SpatialCoverage.created_at, SpatialCoverage.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(statement).scalars())

    def list_temporal(
        self, *, dataset_id: uuid.UUID | None = None, limit: int = 50, offset: int = 0
    ) -> list[TemporalCoverage]:
        """Return one page of temporal coverage rows."""
        statement = select(TemporalCoverage)
        if dataset_id is not None:
            statement = statement.where(TemporalCoverage.dataset_id == dataset_id)
        statement = (
            statement.order_by(TemporalCoverage.created_at, TemporalCoverage.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(statement).scalars())

    def list_freshness(
        self, *, dataset_id: uuid.UUID | None = None, limit: int = 50, offset: int = 0
    ) -> list[DataFreshness]:
        """Return one page of freshness rows."""
        statement = select(DataFreshness)
        if dataset_id is not None:
            statement = statement.where(DataFreshness.dataset_id == dataset_id)
        statement = statement.order_by(DataFreshness.variable).limit(limit).offset(offset)
        return list(self._session.execute(statement).scalars())

    def count_coverage(self, *, dataset_id: uuid.UUID | None = None) -> int:
        """Return the number of temporal coverage rows."""
        statement = select(func.count()).select_from(TemporalCoverage)
        if dataset_id is not None:
            statement = statement.where(TemporalCoverage.dataset_id == dataset_id)
        return int(self._session.execute(statement).scalar_one())
