"""Fire detection and fire-proximity alert services.

Three services live here:

* :class:`FireDetectionService` — reads detections. Detections themselves are
  public scientific data, so any authenticated user may read them; everything
  that is *farm related* is owner-scoped.
* :class:`FireAlertService` — the preliminary early-warning engine. It turns
  detections near a registered field into an alert that carries its evidence.
* :class:`FirmsIngestionService` — records a FIRMS ingestion job and stores
  the detections it returns.

The alert engine states a **proximity**, never a fact about the field:

    "a satellite detected a fire pixel N metres from this field at time T"

It never claims that the farm is burning, it never predicts how the fire
will spread (no wind, no fire-spread model) and it never turns a detection
into an agronomic recommendation.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import cast

from geoalchemy2 import Geography, Geometry
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.db.models.dataset import Dataset
from app.db.models.farm import Field
from app.db.models.fire import (
    CONFIDENCE_LEVELS,
    FireAlert,
    FireAlertDetection,
    FireDetection,
)
from app.db.models.ingestion import IngestionJob
from app.db.repositories.datasets import CoverageRepository
from app.db.repositories.farms import FieldRepository
from app.db.repositories.fires import (
    DetectionDistance,
    FireAlertRepository,
    FireDetectionRepository,
)
from app.db.repositories.ingestion import IngestionRepository
from app.services.datasets import DatasetService
from app.services.ingestion import IngestionOutcome, RequestedJob
from shared_types.geo import GeoPoint, to_postgis_ewkt

logger = get_logger(__name__)

FIRMS_PROVIDER = "NASA_FIRMS"

#: The FIRMS area service accepts at most five days per request.
MAX_FIRMS_DAY_RANGE = 5

#: Default proximity threshold in metres (25 km).
DEFAULT_ALERT_THRESHOLD_M = 25_000.0

#: Default freshness window in hours (48 h).
DEFAULT_ALERT_MAX_AGE_HOURS = 48.0

#: FIRMS confidence vocabulary, ordered from weakest to strongest.
CONFIDENCE_ORDER = CONFIDENCE_LEVELS


@dataclass(frozen=True)
class IngestedDetection:
    """One FIRMS detection in a provider-neutral shape."""

    product_code: str
    satellite: str
    instrument: str
    collection: str
    latitude: float
    longitude: float
    acquired_at: datetime
    confidence: str | None
    confidence_raw: str | None
    brightness: float | None
    brightness_uncertainty: float | None
    frp: float | None
    version: str | None
    day_night: str | None
    source_id: str
    idempotency_key: str
    units: dict = field(default_factory=dict)
    quality_flags: dict = field(default_factory=dict)


@dataclass(frozen=True)
class FireAlertOutcome:
    """What one alert evaluation produced."""

    created: int
    updated: int
    detections: int


def confidence_rank(confidence: str | None) -> int:
    """Return the rank of a confidence label (0 when unknown)."""
    if confidence is None:
        return 0
    try:
        return CONFIDENCE_ORDER.index(confidence) + 1
    except ValueError:
        return 0


class FireDetectionService:
    """Read access to the stored fire detections."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._detections = FireDetectionRepository(session)
        self._fields = FieldRepository(session)

    def list_detections(
        self,
        *,
        limit: int,
        offset: int,
        bbox: tuple[float, float, float, float] | None = None,
        product_code: str | None = None,
        min_confidence: str | None = None,
        acquired_after: datetime | None = None,
        acquired_before: datetime | None = None,
    ) -> tuple[list[FireDetection], int]:
        """Return one page of detections and the total number of matches."""
        detections = self._detections.list_detections(
            limit=limit,
            offset=offset,
            bbox=bbox,
            product_code=product_code,
            min_confidence=min_confidence,
            acquired_after=acquired_after,
            acquired_before=acquired_before,
        )
        total = self._detections.count_detections(
            bbox=bbox,
            product_code=product_code,
            min_confidence=min_confidence,
            acquired_after=acquired_after,
            acquired_before=acquired_before,
        )
        return detections, total

    def get_detection(self, *, detection_id: uuid.UUID) -> FireDetection:
        """Return one detection, or raise `NotFoundError`."""
        detection = self._detections.get(detection_id)
        if detection is None:
            raise NotFoundError("fire detection not found")
        return detection

    def list_near_field(
        self,
        *,
        field_id: uuid.UUID,
        owner_id: uuid.UUID,
        radius_m: float,
        limit: int = 100,
        offset: int = 0,
        min_confidence: str | None = None,
        acquired_after: datetime | None = None,
        acquired_before: datetime | None = None,
    ) -> list[DetectionDistance]:
        """Return the detections near one of the caller's fields."""
        if self._fields.get_owned(field_id, owner_id) is None:
            raise NotFoundError("field not found")
        return self._detections.list_near_field(
            field_id=field_id,
            radius_m=radius_m,
            limit=limit,
            offset=offset,
            min_confidence=min_confidence,
            acquired_after=acquired_after,
            acquired_before=acquired_before,
        )

    def list_near_farm(
        self,
        *,
        farm_id: uuid.UUID,
        owner_id: uuid.UUID,
        radius_m: float,
        limit: int = 100,
        offset: int = 0,
        acquired_after: datetime | None = None,
        acquired_before: datetime | None = None,
    ) -> tuple[list[DetectionDistance], int]:
        """Return one page of detections near a farm's fields and the total count."""
        from app.db.repositories.farms import FarmRepository

        # The ownership check comes first: a farm that belongs to somebody
        # else is reported as "not found" so that its existence and its
        # fields stay hidden.
        if FarmRepository(self._session).get_owned(farm_id, owner_id) is None:
            raise NotFoundError("farm not found")

        fields = self._fields.list_for_farm(farm_id, limit=1000, offset=0)

        collected: list[DetectionDistance] = []
        for farm_field in fields:
            collected.extend(
                self._detections.list_near_field(
                    field_id=farm_field.id,
                    radius_m=radius_m,
                    limit=limit + offset,
                    offset=0,
                    acquired_after=acquired_after,
                    acquired_before=acquired_before,
                )
            )
        # The same detection can be near two fields of one farm; keep the
        # closest occurrence of each detection.
        closest: dict[uuid.UUID, DetectionDistance] = {}
        for item in collected:
            current = closest.get(item.detection.id)
            if current is None or item.distance_m < current.distance_m:
                closest[item.detection.id] = item
        ordered = sorted(closest.values(), key=lambda item: item.distance_m)
        total = self._detections.count_near_fields(
            farm_id=farm_id,
            radius_m=radius_m,
            acquired_after=acquired_after,
            acquired_before=acquired_before,
        )
        return ordered[offset : offset + limit], total


class FireAlertService:
    """The preliminary fire-proximity early-warning engine."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._alerts = FireAlertRepository(session)
        self._detections = FireDetectionRepository(session)

    def generate_for_field(
        self,
        *,
        field: Field,
        detections: list[DetectionDistance],
        threshold_m: float,
        max_age_hours: float,
        now: datetime | None = None,
    ) -> FireAlertOutcome:
        """Turn nearby detections into evidence-backed alerts.

        One alert is created per field, UTC day and threshold, so a day with
        fifty nearby detections produces one alert with fifty pieces of
        evidence rather than fifty alerts.
        """
        moment = now or datetime.now(UTC)
        freshness_cutoff = moment - timedelta(hours=max_age_hours)

        grouped: dict[date, list[DetectionDistance]] = {}
        for item in detections:
            detection = item.detection
            if detection.acquired_at < freshness_cutoff:
                # Too old to act on: the alert must not imply a current fire.
                continue
            if detection.acquired_at > moment + timedelta(hours=1):
                # A detection in the future is a provider clock problem.
                continue
            day = detection.acquired_at.astimezone(UTC).date()
            grouped.setdefault(day, []).append(item)

        created = 0
        updated = 0
        for day, items in grouped.items():
            items.sort(key=lambda item: item.distance_m)
            nearest = items[0]
            window_start = datetime(day.year, day.month, day.day, tzinfo=UTC)
            window_end = window_start + timedelta(days=1)
            idempotency_key = f"FIRE_PROXIMITY:{field.id}:{day.isoformat()}:{int(threshold_m)}"
            age_hours = max(0.0, (moment - nearest.detection.acquired_at).total_seconds() / 3600.0)
            evidence = {
                "statement": (
                    "A satellite fire detection was observed within "
                    f"{int(threshold_m)} m of this field. This is a proximity "
                    "observation, not a verified fire on the field."
                ),
                "provider": nearest.detection.provider,
                "product_code": nearest.detection.product_code,
                "satellite": nearest.detection.satellite,
                "threshold_m": threshold_m,
                "evaluated_at": moment.isoformat(),
                "detections": [
                    {
                        "id": str(item.detection.id),
                        "source_id": item.detection.source_id,
                        "latitude": item.detection.latitude,
                        "longitude": item.detection.longitude,
                        "acquired_at": item.detection.acquired_at.isoformat(),
                        "confidence": item.detection.confidence,
                        "confidence_raw": item.detection.confidence_raw,
                        "frp": item.detection.frp,
                        "brightness": item.detection.brightness,
                        "distance_m": item.distance_m,
                        "inside_field": item.inside_field,
                        "age_hours": max(
                            0.0,
                            (moment - item.detection.acquired_at).total_seconds() / 3600.0,
                        ),
                    }
                    for item in items
                ],
            }

            alert = self._alerts.get_by_idempotency_key(idempotency_key)
            if alert is None:
                alert = FireAlert(
                    field_id=field.id,
                    farm_id=field.farm_id,
                    nearest_detection_id=nearest.detection.id,
                    alert_type="fire_proximity",
                    distance_m=nearest.distance_m,
                    threshold_m=threshold_m,
                    confidence=nearest.detection.confidence,
                    detection_age_hours=age_hours,
                    detection_count=len(items),
                    status="active",
                    window_start=window_start,
                    window_end=window_end,
                    triggered_at=moment,
                    expires_at=moment + timedelta(hours=max_age_hours),
                    evidence=evidence,
                    idempotency_key=idempotency_key,
                )
                self._alerts.add(alert)
                # Flush so that the alert has its identifier before the
                # evidence rows reference it.
                self._session.flush()
                created += 1
            else:
                alert.distance_m = nearest.distance_m
                alert.threshold_m = threshold_m
                alert.confidence = nearest.detection.confidence
                alert.detection_age_hours = age_hours
                alert.detection_count = len(items)
                alert.evidence = evidence
                alert.status = "active"
                alert.triggered_at = moment
                alert.expires_at = moment + timedelta(hours=max_age_hours)
                updated += 1

            linked = {link.detection_id: link for link in self._alerts.list_evidence(alert.id)}
            if linked:
                # Drop evidence that no longer triggers this alert window.
                self._alerts.remove_evidence_except(
                    alert.id, [item.detection.id for item in items]
                )
            for rank, item in enumerate(items, start=1):
                existing = linked.get(item.detection.id)
                if existing is None:
                    self._alerts.add_evidence(
                        FireAlertDetection(
                            alert_id=alert.id,
                            detection_id=item.detection.id,
                            distance_m=item.distance_m,
                            rank=rank,
                        )
                    )
                else:
                    # The alert already exists (a repeated ingestion): keep the
                    # evidence but refresh its distance and rank.
                    existing.distance_m = item.distance_m
                    existing.rank = rank

        if created or updated:
            self._session.commit()
            logger.info(
                "fire.alert.generated",
                field_id=str(field.id),
                created=created,
                updated=updated,
                detections=sum(len(items) for items in grouped.values()),
                threshold_m=threshold_m,
            )
        return FireAlertOutcome(
            created=created,
            updated=updated,
            detections=sum(len(items) for items in grouped.values()),
        )

    def list_for_owner(
        self,
        *,
        owner_id: uuid.UUID,
        limit: int,
        offset: int,
        status: str | None = None,
    ) -> tuple[list[FireAlert], int]:
        """Return one page of the caller's alerts and the total count."""
        alerts = self._alerts.list_for_owner(owner_id, limit=limit, offset=offset, status=status)
        total = self._alerts.count_for_owner(owner_id, status=status)
        return alerts, total

    def list_for_farm(
        self,
        *,
        farm_id: uuid.UUID,
        owner_id: uuid.UUID,
        limit: int,
        offset: int,
        status: str | None = None,
    ) -> tuple[list[FireAlert], int]:
        """Return one page of the alerts of one of the caller's farms."""
        from app.db.repositories.farms import FarmRepository

        if FarmRepository(self._session).get_owned(farm_id, owner_id) is None:
            raise NotFoundError("farm not found")
        alerts = self._alerts.list_for_farm(farm_id, limit=limit, offset=offset, status=status)
        total = self._alerts.count_for_farm(farm_id, status=status)
        return alerts, total

    def expire_stale(self, *, now: datetime | None = None) -> int:
        """Mark alerts whose expiry has passed as expired."""
        moment = now or datetime.now(UTC)
        stale = self._alerts.list_expired_active(before=moment)
        for alert in stale:
            alert.status = "expired"
        if stale:
            self._session.commit()
        return len(stale)


class FirmsIngestionService:
    """Record FIRMS ingestion jobs and store the detections they return."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._jobs = IngestionRepository(session)
        self._fields = FieldRepository(session)
        self._detections = FireDetectionRepository(session)
        self._coverage = CoverageRepository(session)
        self._datasets = DatasetService(session)

    # --- request -------------------------------------------------------------

    def request_ingestion(
        self,
        *,
        user_id: uuid.UUID,
        field_id: uuid.UUID,
        start_date: date,
        end_date: date,
        product: str,
        radius_km: float = 25.0,
    ) -> RequestedJob:
        """Record an idempotent FIRMS ingestion job for one field."""
        from ingestion.providers.firms_products import FIRMS_PRODUCTS

        product_code = product.upper()
        if product_code not in FIRMS_PRODUCTS:
            raise ValidationError(
                f"unknown FIRMS product {product!r}; known products: "
                f"{', '.join(sorted(FIRMS_PRODUCTS))}"
            )
        if end_date < start_date:
            raise ValidationError("end_date must not be before start_date")
        span = (end_date - start_date).days + 1
        if span > MAX_FIRMS_DAY_RANGE:
            raise ValidationError(
                f"the FIRMS area service accepts at most {MAX_FIRMS_DAY_RANGE} days "
                f"per request; the requested window covers {span} days"
            )
        if radius_km <= 0 or radius_km > 500:
            raise ValidationError("radius_km must be within (0, 500]")

        field = self._fields.get_owned(field_id, user_id)
        if field is None:
            raise NotFoundError("field not found")

        idempotency_key = (
            f"{FIRMS_PROVIDER}:area:{field_id}:{product_code}:"
            f"{start_date.isoformat()}:{end_date.isoformat()}:{radius_km:g}"
        )
        existing = self._jobs.get_job_by_idempotency_key(idempotency_key)
        if existing is not None:
            return RequestedJob(job=existing, created=False)

        job = IngestionJob(
            provider=FIRMS_PROVIDER,
            job_type="firms_area",
            status="pending",
            idempotency_key=idempotency_key,
            field_id=field_id,
            requested_by_user_id=user_id,
            requested_start=datetime(start_date.year, start_date.month, start_date.day, tzinfo=UTC),
            requested_end=datetime(end_date.year, end_date.month, end_date.day, tzinfo=UTC),
            requested_parameters={
                "product": product_code,
                "radius_km": radius_km,
                "resolution": FIRMS_PRODUCTS[product_code].temporal_resolution,
            },
            max_attempts=3,
        )
        self._jobs.add_job(job)
        try:
            self._session.commit()
        except IntegrityError:
            # A concurrent identical request may have won the unique-key race;
            # return its job instead of failing this caller.
            self._session.rollback()
            existing = self._jobs.get_job_by_idempotency_key(idempotency_key)
            if existing is not None:
                return RequestedJob(job=existing, created=False)
            raise
        self._session.refresh(job)
        logger.info(
            "firms.ingestion.requested",
            job_id=str(job.id),
            field_id=str(field_id),
            product=product_code,
            start=start_date.isoformat(),
            end=end_date.isoformat(),
            radius_km=radius_km,
        )
        return RequestedJob(job=job, created=True)

    # --- storage -------------------------------------------------------------

    def store_detections(
        self,
        *,
        job_id: uuid.UUID,
        dataset: Dataset,
        detections: list[IngestedDetection],
        provenance: dict,
        coverage: object,
        field_id: uuid.UUID | None = None,
    ) -> IngestionOutcome:
        """Persist the detections of a finished FIRMS job."""
        job = self._jobs.get_job(job_id)
        if job is None:
            raise NotFoundError("ingestion job not found")

        keys = [detection.idempotency_key for detection in detections]
        existing = {row.idempotency_key for row in self._detections.list_by_idempotency_keys(keys)}

        written = 0
        skipped = 0
        missing = 0
        rows: list[FireDetection] = []
        for detection in detections:
            if detection.idempotency_key in existing:
                skipped += 1
                continue
            point = GeoPoint(latitude=detection.latitude, longitude=detection.longitude)
            ewkt = to_postgis_ewkt(point)
            quality_flags = dict(detection.quality_flags)
            if detection.confidence_raw:
                quality_flags.setdefault("confidence_raw", detection.confidence_raw)
            missing_fields: list[str] = []
            if detection.brightness is None:
                missing_fields.append("brightness")
            if detection.frp is None:
                missing_fields.append("frp")
            if not detection.confidence_raw:
                missing_fields.append("confidence_raw")
            if missing_fields:
                missing += 1
                quality_flags.setdefault("missing_data_reason", "provider_empty_value")
                quality_flags.setdefault("missing_fields", missing_fields)
            rows.append(
                FireDetection(
                    dataset_id=dataset.id,
                    provider=FIRMS_PROVIDER,
                    product_code=detection.product_code,
                    satellite=detection.satellite,
                    instrument=detection.instrument,
                    collection=detection.collection,
                    location=cast(Geometry, ewkt),
                    location_geog=cast(Geography, ewkt),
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
                    idempotency_key=detection.idempotency_key,
                    units=dict(detection.units),
                    quality_flags=quality_flags,
                    provenance=provenance,
                )
            )
            # Mark the key immediately so a duplicate inside the same provider
            # payload is skipped as well as a duplicate from an earlier run.
            existing.add(detection.idempotency_key)
            written += 1

        if rows:
            self._detections.add_all(rows)
            self._session.flush()

        now = datetime.now(UTC)
        coverage_start = getattr(coverage, "start_at", None)
        coverage_end = getattr(coverage, "end_at", None)
        if coverage_start and coverage_end:
            self._coverage.upsert_temporal(
                dataset_id=dataset.id,
                start_at=coverage_start,
                end_at=coverage_end,
                status="complete" if missing == 0 else "gappy",
                actual_count=written,
            )
        if written:
            latest = max(row.acquired_at for row in rows)
            self._coverage.upsert_freshness(
                dataset_id=dataset.id,
                variable="fire_detection",
                latest_observed_at=latest,
                latest_ingested_at=now,
                status="fresh",
            )
        if missing:
            self._coverage.record_quality(
                dataset_id=dataset.id,
                variable="fire_detection",
                quality_flag="missing_data",
                count=missing,
                details={"reason": "provider_empty_value"},
            )

        job.status = "succeeded"
        job.completed_at = now
        job.error_detail = None
        self._session.commit()

        logger.info(
            "firms.result.stored",
            job_id=str(job.id),
            dataset=dataset.dataset_code,
            written=written,
            skipped=skipped,
            missing=missing,
        )
        return IngestionOutcome(
            written=written,
            skipped=skipped,
            missing=missing,
            dataset_code=dataset.dataset_code,
        )
