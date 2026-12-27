"""Huey tasks of the ingestion worker (ADR-0010).

The worker is the only component that talks to external providers. It writes
into PostgreSQL and nothing else — other workers learn about the result by
reading the database, never by calling this module.

Start the worker (Windows, PowerShell, from the repository root):

    .\\.venv\\Scripts\\python.exe -m ingestion.main

Design rules honoured here:

* **Idempotency** — the job carries a deterministic natural key and every
  observation carries a deterministic idempotency key, so re-running a job
  never duplicates rows.
* **Retry policy** — Huey retries the task three times with exponential
  backoff; the attempt table records every attempt, successful or not.
* **Structured logging** — every step logs through structlog.
* **Failure reporting** — a failed job keeps its error detail in the database
  so the API can report it.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Sequence
from typing import Any

import httpx
from huey import Huey
from huey.storage import MemoryStorage

from app.core.config import Settings, get_settings
from app.core.db import get_session_factory
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.core.queue import QUEUE_NAME, get_huey
from app.db.geometry import point_from_geometry_value, polygon_ewkt_from_geometry_value
from app.db.repositories.farms import FieldRepository
from app.db.repositories.fires import FireDetectionRepository
from app.db.repositories.ingestion import IngestionRepository
from app.services.datasets import DatasetService
from app.services.ingestion import (
    POWER_DAILY_DATASET_CODE,
    POWER_PROVIDER,
    IngestedCoverage,
    IngestedObservation,
    IngestionService,
)
from ingestion.providers.cache import ResponseCache
from ingestion.providers.errors import ErrorDisposition, ProviderError, classify_error
from ingestion.providers.firms import FirmsBoundingBox, FirmsProvider
from ingestion.providers.power import PowerProvider
from ingestion.providers.rate_limit import RateLimiter

logger = get_logger(__name__)

try:
    huey: Huey = get_huey()
except RuntimeError as exc:  # pragma: no cover - only without a database URL
    # Importing this module must never require a database (tests, tooling).
    # Without a configured queue the tasks still register, but nothing can be
    # enqueued; the API requires the database anyway.
    huey = Huey(
        name=QUEUE_NAME, results=True, utc=True, immediate=False, storage_class=MemoryStorage
    )
    logger.warning("queue.degraded", reason=str(exc), storage="memory")


def build_power_provider(settings: Settings | None = None) -> PowerProvider:
    """Build a POWER adapter from the application configuration."""
    config = settings or get_settings()
    client = httpx.Client(
        timeout=config.power_timeout_seconds,
        headers={"User-Agent": config.power_user_agent},
    )
    return PowerProvider(
        client=client,
        cache=ResponseCache(config.power_cache_dir, ttl_seconds=config.power_cache_ttl_seconds),
        rate_limiter=RateLimiter(config.power_rate_limit_per_second),
        base_url=config.power_base_url,
        community=config.power_community,
        max_retries=config.power_max_retries,
        backoff_base_seconds=config.power_backoff_base_seconds,
    )


def run_power_ingestion(
    job_id: uuid.UUID,
    *,
    session_factory: Callable[[], Any] | None = None,
    provider: PowerProvider | None = None,
) -> dict[str, Any]:
    """Execute one NASA POWER ingestion job.

    The function is deliberately free of Huey specifics so it can be called
    directly from tests and from the queue.
    """
    factory = session_factory or get_session_factory()
    session = factory()
    started = time.monotonic()
    attempt = None
    try:
        service = IngestionService(session)
        job = IngestionRepository(session).get_job(job_id)
        if job is None:
            raise NotFoundError(f"ingestion job {job_id} not found")
        if job.field_id is None:
            raise NotFoundError(f"ingestion job {job_id} has no field")
        field = FieldRepository(session).get(job.field_id)
        if field is None:
            raise NotFoundError(f"field {job.field_id} not found")
        if job.requested_start is None or job.requested_end is None:
            raise NotFoundError(f"ingestion job {job_id} has no date range")

        centroid = point_from_geometry_value(field.centroid)
        start_date = job.requested_start.date()
        end_date = job.requested_end.date()
        variables = (
            tuple((job.requested_parameters or {}).get("variables") or ()) or _default_parameters()
        )

        attempt = service.start_attempt(job.id)
        logger.info(
            "ingestion.started",
            job_id=str(job.id),
            field_id=str(job.field_id),
            attempt=attempt.attempt_number,
            latitude=centroid.latitude,
            longitude=centroid.longitude,
            start=start_date.isoformat(),
            end=end_date.isoformat(),
            parameters=list(variables),
        )

        adapter = provider or build_power_provider()
        result = adapter.fetch_daily_point(
            latitude=centroid.latitude,
            longitude=centroid.longitude,
            start_date=start_date,
            end_date=end_date,
            parameters=variables,
        )

        dataset = DatasetService(session).ensure_registered(
            provider=result.provenance.provider,
            dataset_code=result.provenance.dataset_code,
            name="NASA POWER daily point data (AG community)",
            description=(
                "Daily meteorological and solar reanalysis estimates for a single "
                "WGS84 point, from the POWER native-resolution grid."
            ),
            temporal_resolution="daily",
            units={code: unit for code, unit in result.provenance.native_units.items()},
            documentation_url=result.provenance.documentation_url,
            license_information=result.provenance.license_information,
        )

        outcome = service.store_result(
            job_id=job.id,
            dataset=dataset,
            observations=[
                IngestedObservation(
                    variable=observation.variable,
                    value=observation.value,
                    unit=observation.unit,
                    native_unit=observation.native_unit,
                    observed_at=observation.observed_at,
                    period_end=observation.period_end,
                    observation_type=observation.observation_type,
                    quality_flags=dict(observation.quality_flags),
                    missing_data_reason=observation.missing_data_reason,
                )
                for observation in result.observations
            ],
            provenance=result.provenance.as_dict(),
            coverage=IngestedCoverage(
                temporal_resolution=result.coverage.temporal_resolution,
                start_at=result.coverage.start_at,
                end_at=result.coverage.end_at,
                spatial_resolution=result.coverage.spatial_resolution,
                sources=result.coverage.sources,
                status=result.coverage.status,
            ),
            field_boundary_ewkt=polygon_ewkt_from_geometry_value(field.boundary),
        )

        duration_ms = int((time.monotonic() - started) * 1000)
        service.finish_attempt(
            attempt,
            status="succeeded",
            duration_ms=duration_ms,
            records_written=outcome.written,
        )
        service.record_provider_status(
            provider=POWER_PROVIDER,
            dataset_code=POWER_DAILY_DATASET_CODE,
            succeeded=True,
            latency_ms=duration_ms,
            details={"warnings": result.warnings},
        )
        logger.info(
            "ingestion.succeeded",
            job_id=str(job.id),
            written=outcome.written,
            skipped=outcome.skipped,
            missing=outcome.missing,
            duration_ms=duration_ms,
        )
        return {
            "job_id": str(job.id),
            "written": outcome.written,
            "skipped": outcome.skipped,
            "missing": outcome.missing,
        }
    except Exception as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        _record_failure(
            session,
            job_id=job_id,
            attempt=attempt,
            error=exc,
            duration_ms=duration_ms,
        )
        raise
    finally:
        session.close()


def _record_failure(
    session: Any,
    *,
    job_id: uuid.UUID,
    attempt: Any,
    error: Exception,
    duration_ms: int,
) -> None:
    """Persist the failure of an attempt and of its job."""
    try:
        # The failure may have been a database error that left the transaction
        # aborted; clear it so the failure records can still be written.
        session.rollback()
        service = IngestionService(session)
        if attempt is not None:
            service.finish_attempt(
                attempt,
                status="failed",
                duration_ms=duration_ms,
                error_type=type(error).__name__,
                error_message=str(error)[:2000],
            )
        service.record_failure(
            job_id=job_id,
            error_type=type(error).__name__,
            error_message=str(error),
        )
        service.record_provider_status(
            provider=POWER_PROVIDER,
            dataset_code=POWER_DAILY_DATASET_CODE,
            succeeded=False,
            latency_ms=duration_ms,
            error_message=str(error)[:2000],
        )
    except Exception:  # pragma: no cover - the original error must win
        logger.exception("ingestion.failure_recording_failed", job_id=str(job_id))
    logger.error(
        "ingestion.failed",
        job_id=str(job_id),
        error_type=type(error).__name__,
        message=str(error)[:500],
    )


def _default_parameters() -> Sequence[str]:
    from ingestion.providers.parameters import DEFAULT_DAILY_PARAMETERS

    return DEFAULT_DAILY_PARAMETERS


@huey.task(
    retries=3,
    retry_delay=10,
    retry_backoff=2,
    name="ingest_power_daily",
    timeout=900,
)
def ingest_power_daily(job_id: str) -> dict[str, Any]:
    """Huey entry point: ingest NASA POWER daily data for one field."""
    return run_power_ingestion(uuid.UUID(job_id))


# --- NASA FIRMS ------------------------------------------------------------


def build_firms_provider(settings: Settings | None = None) -> FirmsProvider:
    """Build a FIRMS adapter from the application configuration."""
    config = settings or get_settings()
    client = httpx.Client(
        timeout=config.firms_timeout_seconds,
        headers={"User-Agent": config.firms_user_agent},
    )
    return FirmsProvider(
        client=client,
        cache=ResponseCache(config.firms_cache_dir, ttl_seconds=config.firms_cache_ttl_seconds),
        rate_limiter=RateLimiter(config.firms_rate_limit_per_second),
        map_key=config.firms_map_key,
        base_url=config.firms_base_url,
        max_retries=config.firms_max_retries,
        backoff_base_seconds=config.firms_backoff_base_seconds,
    )


def run_firms_ingestion(
    job_id: uuid.UUID,
    *,
    session_factory: Callable[[], Any] | None = None,
    provider: FirmsProvider | None = None,
    alert_threshold_m: float | None = None,
    alert_max_age_hours: float | None = None,
) -> dict[str, Any]:
    """Execute one NASA FIRMS ingestion job.

    The task is independent of the POWER task: it has its own provider, its
    own job type and its own retry policy, and a FIRMS failure never touches
    a POWER job (or the other way round).
    """
    from app.services.fires import (
        FIRMS_PROVIDER,
        FireAlertService,
        FirmsIngestionService,
        IngestedDetection,
    )
    from ingestion.providers.firms_products import FIRMS_PRODUCTS

    factory = session_factory or get_session_factory()
    session = factory()
    started = time.monotonic()
    attempt = None
    try:
        service = IngestionService(session)
        fires = FirmsIngestionService(session)
        job = IngestionRepository(session).get_job(job_id)
        if job is None:
            raise NotFoundError(f"ingestion job {job_id} not found")
        if job.field_id is None:
            raise NotFoundError(f"ingestion job {job_id} has no field")
        field = FieldRepository(session).get(job.field_id)
        if field is None:
            raise NotFoundError(f"field {job.field_id} not found")
        if job.requested_start is None or job.requested_end is None:
            raise NotFoundError(f"ingestion job {job_id} has no date range")

        parameters = job.requested_parameters or {}
        product_code = str(parameters.get("product") or "VIIRS_SNPP_NRT").upper()
        if product_code not in FIRMS_PRODUCTS:
            raise NotFoundError(f"unknown FIRMS product {product_code!r}")
        radius_km = float(parameters.get("radius_km") or 25.0)

        centroid = point_from_geometry_value(field.centroid)
        start_date = job.requested_start.date()
        end_date = job.requested_end.date()
        bbox = FirmsBoundingBox.around(centroid.latitude, centroid.longitude, radius_km=radius_km)

        attempt = service.start_attempt(job.id)
        logger.info(
            "firms.ingestion.started",
            job_id=str(job.id),
            field_id=str(job.field_id),
            attempt=attempt.attempt_number,
            product=product_code,
            radius_km=radius_km,
            start=start_date.isoformat(),
            end=end_date.isoformat(),
        )

        adapter = provider or build_firms_provider()
        result = adapter.fetch_detections(
            bbox=bbox,
            start_date=start_date,
            end_date=end_date,
            product=product_code,
            day_range=(end_date - start_date).days + 1,
        )

        product_info = FIRMS_PRODUCTS[product_code]
        dataset = DatasetService(session).ensure_registered(
            provider=FIRMS_PROVIDER,
            dataset_code=result.provenance.dataset_code,
            name=product_info.name,
            description=product_info.notes,
            temporal_resolution=product_info.temporal_resolution,
            units=dict(product_info.units),
            documentation_url=result.provenance.documentation_url,
            license_information=result.provenance.license_information,
        )

        outcome = fires.store_detections(
            job_id=job.id,
            dataset=dataset,
            detections=[
                IngestedDetection(
                    product_code=product_code,
                    satellite=detection.satellite,
                    instrument=product_info.instrument,
                    collection=product_info.collection,
                    latitude=detection.latitude,
                    longitude=detection.longitude,
                    acquired_at=detection.acquired_at,
                    confidence=detection.confidence,
                    confidence_raw=detection.confidence_raw,
                    brightness=detection.brightness,
                    brightness_uncertainty=detection.brightness_uncertainty,
                    frp=detection.frp,
                    version=detection.version,
                    day_night=detection.day_night,
                    source_id=detection.source_id,
                    idempotency_key=detection.idempotency_key(product_code),
                    units=dict(product_info.units),
                    quality_flags=dict(detection.extra),
                )
                for detection in result.detections
            ],
            provenance=result.provenance.as_dict(),
            coverage=result.coverage,
            field_id=job.field_id,
        )

        # --- early warning ----------------------------------------------------
        threshold_m = (
            alert_threshold_m
            if alert_threshold_m is not None
            else get_settings().firms_alert_distance_km * 1000.0
        )
        max_age_hours = (
            alert_max_age_hours
            if alert_max_age_hours is not None
            else get_settings().firms_alert_max_age_hours
        )
        nearby = FireDetectionRepository(session).list_near_field(
            field_id=field.id,
            radius_m=threshold_m,
            limit=500,
        )
        alerts = FireAlertService(session).generate_for_field(
            field=field,
            detections=nearby,
            threshold_m=threshold_m,
            max_age_hours=max_age_hours,
        )

        duration_ms = int((time.monotonic() - started) * 1000)
        service.finish_attempt(
            attempt,
            status="succeeded",
            duration_ms=duration_ms,
            records_written=outcome.written,
        )
        service.record_provider_status(
            provider=FIRMS_PROVIDER,
            dataset_code=result.provenance.dataset_code,
            succeeded=True,
            latency_ms=duration_ms,
            details={"warnings": result.warnings},
        )
        logger.info(
            "firms.ingestion.succeeded",
            job_id=str(job.id),
            written=outcome.written,
            skipped=outcome.skipped,
            missing=outcome.missing,
            alerts_created=alerts.created,
            alerts_updated=alerts.updated,
            duration_ms=duration_ms,
        )
        return {
            "job_id": str(job.id),
            "written": outcome.written,
            "skipped": outcome.skipped,
            "missing": outcome.missing,
            "alerts_created": alerts.created,
            "alerts_updated": alerts.updated,
        }
    except Exception as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        _record_firms_failure(
            session,
            job_id=job_id,
            attempt=attempt,
            error=exc,
            duration_ms=duration_ms,
        )
        raise
    finally:
        session.close()


def _record_firms_failure(
    session: Any,
    *,
    job_id: uuid.UUID,
    attempt: Any,
    error: Exception,
    duration_ms: int,
) -> None:
    """Persist the failure of a FIRMS attempt and of its job."""
    from app.services.fires import FIRMS_PROVIDER

    try:
        # The failure may have been a database error that left the transaction
        # aborted; clear it so the failure records can still be written.
        session.rollback()
        service = IngestionService(session)
        if attempt is not None:
            service.finish_attempt(
                attempt,
                status="failed",
                duration_ms=duration_ms,
                error_type=type(error).__name__,
                error_message=str(error)[:2000],
            )
        service.record_failure(
            job_id=job_id,
            error_type=type(error).__name__,
            error_message=str(error),
        )
        service.record_provider_status(
            provider=FIRMS_PROVIDER,
            dataset_code=None,
            succeeded=False,
            latency_ms=duration_ms,
            error_message=str(error)[:2000],
        )
    except Exception:  # pragma: no cover - the original error must win
        logger.exception("firms.failure_recording_failed", job_id=str(job_id))
    logger.error(
        "firms.ingestion.failed",
        job_id=str(job_id),
        error_type=type(error).__name__,
        message=str(error)[:500],
    )


@huey.task(
    retries=3,
    retry_delay=15,
    retry_backoff=2,
    name="ingest_firms_area",
    timeout=900,
)
def ingest_firms_area(job_id: str) -> dict[str, Any]:
    """Huey entry point: ingest NASA FIRMS detections for one field area.

    Only transient provider failures are re-raised for Huey's retry/backoff
    policy. Missing/rejected credentials and malformed responses have already
    been persisted as failed jobs and cannot be fixed by another attempt.
    """
    try:
        return run_firms_ingestion(uuid.UUID(job_id))
    except ProviderError as exc:
        if classify_error(exc) is ErrorDisposition.TRANSIENT:
            raise
        return {
            "job_id": job_id,
            "status": "failed",
            "error_type": type(exc).__name__,
            "retried": False,
        }
