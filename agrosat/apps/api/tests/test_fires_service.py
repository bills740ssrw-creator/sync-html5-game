"""Unit tests for FIRMS detection storage (no database required)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import Mock

from sqlalchemy.exc import IntegrityError

from app.db.repositories.fires import DetectionDistance
from app.services.fires import (
    FireAlertService,
    FireDetectionService,
    FirmsIngestionService,
    IngestedDetection,
)


def _detection(
    *,
    brightness: float | None,
    frp: float | None,
    confidence_raw: str | None = "nominal",
) -> IngestedDetection:
    return IngestedDetection(
        product_code="MODIS_SP",
        satellite="AQUA_MA_MODIS",
        instrument="MODIS",
        collection="MODIS_SP",
        latitude=20.05,
        longitude=78.05,
        acquired_at=datetime(2026, 11, 1, 13, 45, tzinfo=UTC),
        confidence="nominal" if confidence_raw else None,
        confidence_raw=confidence_raw,
        brightness=brightness,
        brightness_uncertainty=5.0,
        frp=frp,
        version=None,
        day_night="D",
        source_id="source-id",
        idempotency_key=f"FIRMS:MODIS_SP:{uuid.uuid4().hex}",
    )


def _service() -> tuple[FirmsIngestionService, Mock, Mock]:
    session = Mock()
    service = FirmsIngestionService(session)
    service._jobs = Mock()  # noqa: SLF001
    job = SimpleNamespace(id=uuid.uuid4(), status="running", completed_at=None, error_detail=None)
    service._jobs.get_job.return_value = job  # noqa: SLF001
    service._detections = Mock()  # noqa: SLF001
    service._detections.list_by_idempotency_keys.return_value = []  # noqa: SLF001
    coverage = Mock()
    service._coverage = coverage  # noqa: SLF001
    return service, coverage, session


def _store(service: FirmsIngestionService, detection: IngestedDetection) -> object:
    return service.store_detections(
        job_id=uuid.uuid4(),
        dataset=SimpleNamespace(id=uuid.uuid4(), dataset_code="FIRMS_MODIS_SP"),  # type: ignore[arg-type]
        detections=[detection],
        provenance={"provider": "NASA_FIRMS"},
        coverage=SimpleNamespace(
            start_at=datetime(2026, 11, 1, tzinfo=UTC),
            end_at=datetime(2026, 11, 2, tzinfo=UTC),
        ),
    )


def test_missing_frp_marks_coverage_gappy() -> None:
    """A detection missing FRP is incomplete even when brightness is present."""
    service, coverage, _ = _service()

    outcome = _store(service, _detection(brightness=320.4, frp=None))

    assert outcome.missing == 1
    assert coverage.upsert_temporal.call_args.kwargs["status"] == "gappy"
    stored = service._detections.add_all.call_args.args[0][0]  # noqa: SLF001
    assert stored.quality_flags["missing_data_reason"] == "provider_empty_value"
    assert stored.quality_flags["missing_fields"] == ["frp"]


def test_missing_confidence_marks_coverage_gappy() -> None:
    """A detection without provider confidence is incomplete."""
    service, coverage, _ = _service()

    outcome = _store(service, _detection(brightness=320.4, frp=12.5, confidence_raw=None))

    assert outcome.missing == 1
    assert coverage.upsert_temporal.call_args.kwargs["status"] == "gappy"
    stored = service._detections.add_all.call_args.args[0][0]  # noqa: SLF001
    assert stored.quality_flags["missing_fields"] == ["confidence_raw"]


def test_complete_detection_marks_coverage_complete() -> None:
    """Brightness and FRP present means the detection is complete."""
    service, coverage, _ = _service()

    outcome = _store(service, _detection(brightness=320.4, frp=12.5))

    assert outcome.missing == 0
    assert coverage.upsert_temporal.call_args.kwargs["status"] == "complete"
    stored = service._detections.add_all.call_args.args[0][0]  # noqa: SLF001
    assert "missing_data_reason" not in stored.quality_flags


def test_missing_detection_records_quality_information() -> None:
    """Incomplete detections increment the dataset's missing-data quality counter."""
    service, coverage, _ = _service()

    _store(service, _detection(brightness=320.4, frp=None))

    coverage.record_quality.assert_called_once()
    kwargs = coverage.record_quality.call_args.kwargs
    assert kwargs["variable"] == "fire_detection"
    assert kwargs["quality_flag"] == "missing_data"
    assert kwargs["count"] == 1
    assert kwargs["details"] == {"reason": "provider_empty_value"}


def test_firms_duplicate_request_race_returns_the_winning_job() -> None:
    """An idempotency-key collision during commit reuses the concurrent job."""
    session = Mock()
    service = FirmsIngestionService(session)
    field_id = uuid.uuid4()
    existing = SimpleNamespace(id=uuid.uuid4())
    service._fields = Mock()  # noqa: SLF001
    service._fields.get_owned.return_value = SimpleNamespace(id=field_id)  # noqa: SLF001
    service._jobs = Mock()  # noqa: SLF001
    service._jobs.get_job_by_idempotency_key.side_effect = [None, existing]  # noqa: SLF001
    session.commit.side_effect = IntegrityError("INSERT", {}, Exception("duplicate key"))

    result = service.request_ingestion(
        user_id=uuid.uuid4(),
        field_id=field_id,
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 1),
        product="MODIS_SP",
        radius_km=25.0,
    )

    assert result.created is False
    assert result.job is existing
    session.rollback.assert_called_once()
    session.refresh.assert_not_called()


def test_list_near_farm_returns_page_and_distinct_total() -> None:
    """The farm nearby read reports the total separately from the page slice."""
    session = Mock()
    farm_result = Mock()
    farm_result.scalar_one_or_none.return_value = SimpleNamespace(id=uuid.uuid4())
    session.execute.return_value = farm_result
    service = FireDetectionService(session)
    farm_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    first_field = SimpleNamespace(id=uuid.uuid4())
    second_field = SimpleNamespace(id=uuid.uuid4())
    service._fields = Mock()  # noqa: SLF001
    service._fields.list_for_farm.return_value = [first_field, second_field]  # noqa: SLF001
    service._detections = Mock()  # noqa: SLF001
    near_second = SimpleNamespace(id=uuid.uuid4())
    near_first = SimpleNamespace(id=uuid.uuid4())
    far = SimpleNamespace(id=uuid.uuid4())
    service._detections.list_near_field.side_effect = [  # noqa: SLF001
        [
            DetectionDistance(detection=near_first, distance_m=100.0, inside_field=False),
            DetectionDistance(detection=near_second, distance_m=200.0, inside_field=False),
        ],
        [
            DetectionDistance(detection=near_second, distance_m=50.0, inside_field=False),
            DetectionDistance(detection=far, distance_m=300.0, inside_field=False),
        ],
    ]
    service._detections.count_near_fields.return_value = 7  # noqa: SLF001

    page, total = service.list_near_farm(
        farm_id=farm_id,
        owner_id=owner_id,
        radius_m=1000.0,
        limit=2,
        offset=1,
    )

    assert [item.detection.id for item in page] == [near_first.id, far.id]
    assert total == 7
    service._detections.count_near_fields.assert_called_once_with(  # noqa: SLF001
        farm_id=farm_id,
        radius_m=1000.0,
        acquired_after=None,
        acquired_before=None,
    )


def _detection_item(detection_id: uuid.UUID, acquired_at: datetime) -> DetectionDistance:
    detection = SimpleNamespace(
        id=detection_id,
        acquired_at=acquired_at,
        provider="NASA_FIRMS",
        product_code="MODIS_SP",
        satellite="AQUA_MA_MODIS",
        source_id="source-id",
        latitude=20.0,
        longitude=78.0,
        confidence="nominal",
        confidence_raw="nominal",
        frp=10.0,
        brightness=300.0,
    )
    return DetectionDistance(detection=detection, distance_m=1200.0, inside_field=False)


def test_alert_re_evaluation_removes_stale_evidence_links() -> None:
    """Re-evaluating an alert drops evidence detections that no longer trigger it."""
    session = Mock()
    service = FireAlertService(session)
    service._alerts = Mock()  # noqa: SLF001
    service._detections = Mock()  # noqa: SLF001
    field = SimpleNamespace(id=uuid.uuid4(), farm_id=uuid.uuid4())
    now = datetime(2026, 11, 1, 14, 0, tzinfo=UTC)
    item = _detection_item(uuid.uuid4(), datetime(2026, 11, 1, 13, 45, tzinfo=UTC))
    stale_id = uuid.uuid4()
    alert = SimpleNamespace(
        id=uuid.uuid4(),
        distance_m=0.0,
        threshold_m=25_000.0,
        confidence=None,
        detection_age_hours=0.0,
        detection_count=0,
        evidence={},
        status="active",
        triggered_at=now,
        expires_at=now,
    )
    service._alerts.get_by_idempotency_key.return_value = alert  # noqa: SLF001
    service._alerts.list_evidence.return_value = [  # noqa: SLF001
        SimpleNamespace(detection_id=stale_id, distance_m=900.0, rank=1)
    ]

    outcome = service.generate_for_field(
        field=field,
        detections=[item],
        threshold_m=25_000.0,
        max_age_hours=48.0,
        now=now,
    )

    assert outcome.updated == 1
    service._alerts.remove_evidence_except.assert_called_once_with(  # noqa: SLF001
        alert.id, [item.detection.id]
    )
    service._alerts.add_evidence.assert_called_once()  # noqa: SLF001
    session.commit.assert_called_once()
