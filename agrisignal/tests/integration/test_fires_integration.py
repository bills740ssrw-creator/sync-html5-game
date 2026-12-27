r"""Integration tests for the NASA FIRMS ingestion and the fire-alert engine.

Requires PostgreSQL + PostGIS. The FIRMS service is replaced by a
deterministic stub, so the test never touches the network — it proves that the
Huey task, the PostGIS spatial queries, the distance calculation and the
alert engine work against a real database, and that a re-run does not
duplicate detections or alerts.

Every test uses its own piece of land (a distinct longitude offset) so that
the detections of one test never leak into the next one.

Run it with:

    $env:AGROSAT_DATABASE_URL = "postgresql+psycopg://agrosat:agrosat@localhost:5432/agrosat"
    .\.venv\Scripts\alembic.exe -c apps\api\alembic.ini upgrade head
    .\.venv\Scripts\python.exe -m pytest tests\integration -q
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.db import dispose_engine
from app.db.models.dataset import Dataset
from app.db.models.farm import Farm, Field
from app.db.models.fire import FireAlert, FireAlertDetection, FireDetection
from app.db.models.ingestion import IngestionAttempt, IngestionJob
from app.db.models.user import User
from app.services.fires import FireAlertService, FireDetectionService, FirmsIngestionService
from ingestion.providers.base import Provenance, ProviderCoverage
from ingestion.providers.firms import FirmsDetection, FirmsResult

pytestmark = pytest.mark.integration

#: Base latitude of the test fields (India, the milestone geography).
LATITUDE = 20.05


def _recent_acquired_at() -> datetime:
    """An acquisition time one hour ago — fresh enough for the alert engine."""
    moment = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    return moment - timedelta(hours=1)


def _geometry(offset: float) -> tuple[str, str, float, float]:
    """Return the boundary EWKT, centroid EWKT and the detection longitudes.

    `offset` shifts the test field eastwards so that two tests never share
    the same piece of land.
    """
    west = 78.0 + offset
    east = west + 0.1
    boundary = f"SRID=4326;POLYGON (({west} 20, {east} 20, {east} 20.1, {west} 20.1, {west} 20))"
    centroid = f"SRID=4326;POINT ({(west + east) / 2} {LATITUDE})"
    inside_longitude = west + 0.06
    outside_longitude = east + 0.02
    return boundary, centroid, inside_longitude, outside_longitude


class _StubFirmsProvider:
    """FIRMS stub returning fixed detections — no network involved."""

    def __init__(
        self,
        inside_longitude: float,
        outside_longitude: float,
        *,
        acquired_at: datetime | None = None,
    ) -> None:
        self.calls: list[dict[str, Any]] = []
        moment = acquired_at or _recent_acquired_at()
        self._detections = [
            FirmsDetection(
                latitude=20.06,
                longitude=inside_longitude,
                satellite="AQUA_MA_MODIS",
                acquired_at=moment,
                confidence="nominal",
                confidence_raw="nominal",
                brightness=320.4,
                brightness_uncertainty=5.0,
                frp=12.5,
                version=None,
                day_night=None,
                extra={},
            ),
            FirmsDetection(
                latitude=20.06,
                longitude=outside_longitude,
                satellite="AQUA_MA_MODIS",
                acquired_at=moment,
                confidence="high",
                confidence_raw="high",
                brightness=315.2,
                brightness_uncertainty=4.5,
                frp=30.1,
                version=None,
                day_night=None,
                extra={},
            ),
        ]

    @property
    def expected_keys(self) -> set[str]:
        """The idempotency keys the stored detections must have."""
        return {f"FIRMS:MODIS_SP:{detection.source_id}" for detection in self._detections}

    def fetch_detections(self, **kwargs: Any) -> FirmsResult:
        self.calls.append(kwargs)
        return FirmsResult(
            detections=self._detections,
            provenance=Provenance(
                provider="NASA_FIRMS",
                dataset_code="FIRMS_MODIS_SP",
                landing_page="https://firms.modaps.eosdis.nasa.gov/",
                documentation_url="https://firms.modaps.eosdis.nasa.gov/api/area/",
                license_information="NASA open data policy",
                attribution="Fire Information for Resource Management System (FIRMS) by NASA",
                request_url=("https://firms.modaps.eosdis.nasa.gov/api/area/csv/***/MODIS_SP/..."),
                retrieved_at=datetime(2026, 11, 2, tzinfo=UTC),
                collection="MODIS Collection 6.1",
                native_units={"frp": "MW", "brightness": "K"},
                extra={"product_code": "MODIS_SP"},
            ),
            coverage=ProviderCoverage(
                dataset_code="FIRMS_MODIS_SP",
                temporal_resolution="daily",
                start_at=datetime(2026, 11, 1, tzinfo=UTC),
                end_at=datetime(2026, 11, 2, tzinfo=UTC),
                spatial_resolution="1 km",
                sources=("Terra and Aqua",),
            ),
            warnings=[],
            request_url="https://firms.modaps.eosdis.nasa.gov/api/area/csv/***/MODIS_SP/...",
        )


def _seed(
    session: Session,
    offset: float,
    owner_id: uuid.UUID | None = None,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, float, float]:
    """Create a farm and a field; return the ids and the detection longitudes.

    `owner_id` attaches the farm to an existing user (used by the HTTP test,
    where the users come from the API).
    """
    # Each seeded field gets its own land, including across repeated local test
    # runs. The deterministic fixtures must not turn into nearby detections for
    # a later test's alert. Keep the resulting longitudes inside WGS84 bounds.
    unique_offset = offset - 70.0 + (uuid.uuid4().int % 14_000) / 100.0
    boundary, centroid, inside_longitude, outside_longitude = _geometry(unique_offset)
    if owner_id is None:
        user = User(
            email=f"fires-{uuid.uuid4().hex[:8]}@example.test",
            password_hash="$argon2id$integration-test",
            display_name="Fire Integration User",
            preferred_language="en",
        )
        session.add(user)
        session.flush()
        owner_id = user.id
    farm = Farm(owner_id=owner_id, name="Fire Integration Farm", country_code="IN")
    session.add(farm)
    session.flush()
    field = Field(
        farm_id=farm.id,
        name="Fire Integration Field",
        boundary=cast(Any, boundary),
        centroid=cast(Any, centroid),
        area=1.0,
        area_unit="ha",
    )
    session.add(field)
    session.commit()
    return owner_id, farm.id, field.id, inside_longitude, outside_longitude


def _request_job(
    session: Session,
    *,
    user_id: uuid.UUID,
    field_id: uuid.UUID,
) -> uuid.UUID:
    """Record a FIRMS ingestion job for one field."""
    requested = FirmsIngestionService(session).request_ingestion(
        user_id=user_id,
        field_id=field_id,
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 1),
        product="MODIS_SP",
        radius_km=25.0,
    )
    return requested.job.id


def _run_task(
    monkeypatch: pytest.MonkeyPatch,
    job_id: uuid.UUID,
    provider: _StubFirmsProvider,
) -> None:
    """Execute the FIRMS Huey task twice through the real queue."""
    from ingestion import tasks

    monkeypatch.setattr(tasks, "build_firms_provider", lambda *args, **kwargs: provider)
    huey = tasks.huey
    previous_immediate = huey.immediate
    huey.immediate = True  # execute the task inline, through the real queue
    try:
        tasks.ingest_firms_area(str(job_id))
        # A second run of the same job must not duplicate anything.
        tasks.ingest_firms_area(str(job_id))
    finally:
        huey.immediate = previous_immediate
        dispose_engine()


def test_firms_task_stores_detections_and_is_idempotent(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The queued task persists provenance-complete detections exactly once."""
    with Session(engine) as session:
        user_id, _farm_id, field_id, inside_longitude, outside_longitude = _seed(session, 0.0)
        job_id = _request_job(session, user_id=user_id, field_id=field_id)

    provider = _StubFirmsProvider(inside_longitude, outside_longitude)
    _run_task(monkeypatch, job_id, provider)

    with Session(engine) as session:
        stored_job = session.get(IngestionJob, job_id)
        assert stored_job is not None
        assert stored_job.status == "succeeded"
        assert stored_job.provider == "NASA_FIRMS"
        assert stored_job.attempt_count >= 1

        attempts = list(
            session.execute(
                select(IngestionAttempt).where(IngestionAttempt.job_id == job_id)
            ).scalars()
        )
        assert len(attempts) >= 1
        assert attempts[0].status in {"succeeded", "failed"}

        nearby = FireDetectionService(session).list_near_field(
            field_id=field_id,
            owner_id=user_id,
            radius_m=10_000.0,
        )
        rows = [
            item.detection
            for item in nearby
            if item.detection.idempotency_key in provider.expected_keys
        ]
        assert len(rows) == 2, "the second run must not duplicate detections"

        first = rows[0]
        assert first.provider == "NASA_FIRMS"
        assert first.satellite == "AQUA_MA_MODIS"
        assert first.instrument == "MODIS"
        assert first.confidence in {"low", "nominal", "high"}
        assert first.confidence_raw in {"low", "nominal", "high"}
        assert first.provenance["provider"] == "NASA_FIRMS"
        assert first.provenance["request_url"]
        assert first.units["frp"] == "MW"
        assert first.acquired_at is not None
        assert first.ingested_at is not None
        assert first.source_id
        assert first.idempotency_key.startswith("FIRMS:MODIS_SP:")

        datasets = session.execute(
            select(func.count()).select_from(Dataset).where(Dataset.provider == "NASA_FIRMS")
        ).scalar_one()
        assert int(datasets) >= 1


def test_spatial_filtering_and_distance_use_postgis(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Detections are filtered by geometry and measured in metres."""
    with Session(engine) as session:
        user_id, _farm_id, field_id, inside_longitude, outside_longitude = _seed(session, 0.4)
        job_id = _request_job(session, user_id=user_id, field_id=field_id)

    provider = _StubFirmsProvider(inside_longitude, outside_longitude)
    _run_task(monkeypatch, job_id, provider)

    with Session(engine) as session:
        service = FireDetectionService(session)
        nearby = [
            item
            for item in service.list_near_field(
                field_id=field_id,
                owner_id=user_id,
                radius_m=25_000.0,
            )
            if item.detection.idempotency_key in provider.expected_keys
        ]
        assert len(nearby) == 2

        inside = [item for item in nearby if item.inside_field]
        assert len(inside) == 1, "the detection inside the polygon has distance zero"
        assert inside[0].distance_m == 0.0

        outside = [item for item in nearby if not item.inside_field]
        assert len(outside) == 1
        # The distant detection is about 0.02 degrees east of the field
        # boundary, which is roughly 2 km at 20 degrees north.
        assert 1_500.0 < outside[0].distance_m < 3_000.0

        close = [
            item
            for item in service.list_near_field(
                field_id=field_id,
                owner_id=user_id,
                radius_m=1_500.0,
            )
            if item.detection.idempotency_key in provider.expected_keys
        ]
        assert len(close) == 1
        assert close[0].inside_field is True


def test_duplicate_detections_are_ignored(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same detection ingested twice is stored once."""
    with Session(engine) as session:
        user_id, _farm_id, field_id, inside_longitude, outside_longitude = _seed(session, 0.8)
        job_id = _request_job(session, user_id=user_id, field_id=field_id)

    provider = _StubFirmsProvider(inside_longitude, outside_longitude)
    _run_task(monkeypatch, job_id, provider)

    with Session(engine) as session:
        nearby = FireDetectionService(session).list_near_field(
            field_id=field_id,
            owner_id=user_id,
            radius_m=10_000.0,
        )
        keys = [
            item.detection.idempotency_key
            for item in nearby
            if item.detection.idempotency_key in provider.expected_keys
        ]
        assert len(keys) == 2
        assert len(set(keys)) == 2, "the idempotency keys are unique"

        duplicates = session.execute(
            select(func.count())
            .select_from(FireDetection)
            .where(FireDetection.idempotency_key.in_(keys))
        ).scalar_one()
        assert int(duplicates) == 2


def test_fire_alert_is_evidence_backed(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An alert stores its distance, its evidence and its triggering detection."""
    acquired = _recent_acquired_at()
    with Session(engine) as session:
        user_id, farm_id, field_id, inside_longitude, outside_longitude = _seed(session, 1.2)
        job_id = _request_job(session, user_id=user_id, field_id=field_id)

    provider = _StubFirmsProvider(inside_longitude, outside_longitude, acquired_at=acquired)
    _run_task(monkeypatch, job_id, provider)

    with Session(engine) as session:
        alerts = [
            alert
            for alert in session.execute(select(FireAlert)).scalars()
            if alert.field_id == field_id
        ]
        assert len(alerts) == 1, "one alert per field, day and threshold"

        alert = alerts[0]
        assert alert.farm_id == farm_id
        assert alert.alert_type == "fire_proximity"
        assert alert.distance_m >= 0.0
        assert alert.threshold_m == 25_000.0
        assert alert.detection_count == 2
        assert alert.confidence in {"low", "nominal", "high"}
        assert alert.evidence["detections"], "the alert carries its evidence"
        assert alert.evidence["statement"]
        assert "not a verified fire" in alert.evidence["statement"]
        assert alert.window_start == datetime(
            acquired.year, acquired.month, acquired.day, tzinfo=UTC
        )
        assert alert.idempotency_key.startswith("FIRE_PROXIMITY:")

        links = list(
            session.execute(
                select(FireAlertDetection).where(FireAlertDetection.alert_id == alert.id)
            ).scalars()
        )
        assert len(links) == 2
        assert {link.rank for link in links} == {1, 2}


def test_stale_detections_do_not_raise_an_alert(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A detection older than the freshness window never raises an alert."""
    stale = datetime.now(UTC) - timedelta(days=30)
    with Session(engine) as session:
        user_id, _farm_id, field_id, inside_longitude, outside_longitude = _seed(session, 1.6)
        job_id = _request_job(session, user_id=user_id, field_id=field_id)

    provider = _StubFirmsProvider(inside_longitude, outside_longitude, acquired_at=stale)
    _run_task(monkeypatch, job_id, provider)

    with Session(engine) as session:
        alerts = [
            alert
            for alert in session.execute(select(FireAlert)).scalars()
            if alert.field_id == field_id
        ]
        assert alerts == [], "a stale detection must not raise an alert"

        nearby = FireDetectionService(session).list_near_field(
            field_id=field_id,
            owner_id=user_id,
            radius_m=10_000.0,
        )
        stored = [
            item for item in nearby if item.detection.idempotency_key in provider.expected_keys
        ]
        assert len(stored) == 2, "the detections are still stored"


def test_alerts_are_owner_scoped(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Another user cannot see the alerts of a farm they do not own."""
    from app.core.errors import NotFoundError

    with Session(engine) as session:
        owner_id, farm_id, field_id, inside_longitude, outside_longitude = _seed(session, 2.0)
        other_id, _other_farm, _other_field, _i, _o = _seed(session, 2.4)
        job_id = _request_job(session, user_id=owner_id, field_id=field_id)

    provider = _StubFirmsProvider(inside_longitude, outside_longitude)
    _run_task(monkeypatch, job_id, provider)

    with Session(engine) as session:
        service = FireAlertService(session)
        mine, total = service.list_for_owner(owner_id=owner_id, limit=10, offset=0)
        assert total >= 1
        assert all(alert.farm_id == farm_id for alert in mine)

        theirs, other_total = service.list_for_owner(owner_id=other_id, limit=10, offset=0)
        assert other_total == 0
        assert theirs == []

        with pytest.raises(NotFoundError):
            service.list_for_farm(farm_id=farm_id, owner_id=other_id, limit=10, offset=0)


def test_http_api_enforces_ownership(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The HTTP API hides the fires and alerts of a farm from other users."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as client:
        owner_registration = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"owner-{uuid.uuid4().hex[:8]}@example.test",
                "password": "correct-horse-battery-staple",
                "display_name": "Owner",
            },
        ).json()
        other_registration = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"other-{uuid.uuid4().hex[:8]}@example.test",
                "password": "correct-horse-battery-staple",
                "display_name": "Other",
            },
        ).json()

        owner_token = owner_registration["access_token"]
        other_token = other_registration["access_token"]
        owner_user_id = uuid.UUID(owner_registration["user"]["id"])

    with Session(engine) as session:
        owner_id, farm_id, field_id, inside_longitude, outside_longitude = _seed(
            session, 2.8, owner_id=owner_user_id
        )
        assert owner_id == owner_user_id
        job_id = _request_job(session, user_id=owner_id, field_id=field_id)

    provider = _StubFirmsProvider(inside_longitude, outside_longitude)
    _run_task(monkeypatch, job_id, provider)

    with TestClient(create_app()) as client:
        owner_headers = {"Authorization": f"Bearer {owner_token}"}
        other_headers = {"Authorization": f"Bearer {other_token}"}

        # The global detection list is readable by every authenticated user.
        detections = client.get("/api/v1/fires", headers=owner_headers)
        assert detections.status_code == 200
        assert detections.json()["total"] >= 2

        # The farm-related reads are owner-scoped.
        own_fires = client.get(f"/api/v1/farms/{farm_id}/fires", headers=owner_headers)
        assert own_fires.status_code == 200
        assert own_fires.json()["total"] >= 2

        foreign_fires = client.get(f"/api/v1/farms/{farm_id}/fires", headers=other_headers)
        assert foreign_fires.status_code == 404

        own_alerts = client.get("/api/v1/fire-alerts", headers=owner_headers)
        assert own_alerts.status_code == 200
        assert own_alerts.json()["total"] >= 1

        other_alerts = client.get("/api/v1/fire-alerts", headers=other_headers)
        assert other_alerts.status_code == 200
        assert other_alerts.json()["total"] == 0

        foreign_alerts = client.get(f"/api/v1/farms/{farm_id}/fire-alerts", headers=other_headers)
        assert foreign_alerts.status_code == 404
