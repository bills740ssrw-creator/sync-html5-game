"""DB-less contract tests for the fire detection and alert endpoints.

The tests below exercise the request validation that happens before the
database is touched: bounded geographic queries, supported products, radius
limits and date handling. The database-backed behaviour (persistence,
spatial filtering, ownership) is covered by `tests/integration`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_db
from app.db.models.user import User
from app.db.repositories.fires import DetectionDistance
from app.services.fires import FireDetectionService

UUID_STRING = "00000000-0000-0000-0000-0000000000f1"
OTHER_UUID_STRING = "00000000-0000-0000-0000-0000000000f2"


def _inert_session() -> Iterator[object]:
    """Yield an object that cannot run a query."""
    yield object()


@pytest.fixture()
def anonymous_client(client: TestClient) -> Iterator[TestClient]:
    """A client without a token and without a database."""
    app = cast(FastAPI, client.app)
    app.dependency_overrides[get_db] = _inert_session
    try:
        yield client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def fires_client(anonymous_client: TestClient) -> Iterator[TestClient]:
    """An authenticated client whose database dependency is inert."""
    app = cast(FastAPI, anonymous_client.app)
    user = User(
        id=uuid.UUID(UUID_STRING),
        email="fire-contract@example.test",
        password_hash="not-used-by-this-fixture",
        display_name="Fire Contract",
        preferred_language="en",
        is_active=True,
    )
    app.dependency_overrides[get_current_user] = lambda: user
    yield anonymous_client


def _message(response: Any) -> str:
    """Return the message of the API error envelope."""
    return str(response.json()["error"]["message"])


def test_bbox_must_be_complete(fires_client: TestClient) -> None:
    """A partial bounding box is rejected instead of silently ignored."""
    response = fires_client.get("/api/v1/fires?west=77.5&south=19.5")

    assert response.status_code == 422
    assert "west, south, east and north" in _message(response)


def test_bbox_must_be_ordered(fires_client: TestClient) -> None:
    """A box with west >= east is rejected."""
    response = fires_client.get("/api/v1/fires?west=78.5&south=19.5&east=77.5&north=20.5")

    assert response.status_code == 422
    assert "west < east" in _message(response)


def test_bbox_is_bounded_to_ten_degrees_per_axis(fires_client: TestClient) -> None:
    """One request may not ask for an unbounded slice of the planet."""
    response = fires_client.get("/api/v1/fires?west=60&south=10&east=90&north=30")

    assert response.status_code == 422
    assert "10.0 degrees per axis" in _message(response)


def test_bbox_longitudes_are_bounded(fires_client: TestClient) -> None:
    """Longitudes outside [-180, 180] are rejected."""
    response = fires_client.get("/api/v1/fires?west=-200&south=10&east=20&north=30")

    assert response.status_code == 422


def test_confidence_filter_only_accepts_the_documented_values(
    fires_client: TestClient,
) -> None:
    """An unknown confidence level is a client error."""
    response = fires_client.get("/api/v1/fires?min_confidence=medium")

    assert response.status_code == 422


def test_radius_is_bounded_to_500_kilometres(fires_client: TestClient) -> None:
    """A proximity query may not span half the planet."""
    response = fires_client.get(f"/api/v1/farms/{UUID_STRING}/fires?radius_km=900")

    assert response.status_code == 422


def test_radius_must_be_positive(fires_client: TestClient) -> None:
    """A zero or negative radius is a client error."""
    response = fires_client.get(f"/api/v1/farms/{UUID_STRING}/fires?radius_km=0")

    assert response.status_code == 422


def test_alert_status_filter_only_accepts_known_statuses(fires_client: TestClient) -> None:
    """The alert status filter is a closed vocabulary."""
    response = fires_client.get("/api/v1/fire-alerts?status=burning")

    assert response.status_code == 422


def test_firms_ingestion_rejects_a_malformed_date(fires_client: TestClient) -> None:
    """The FIRMS ingestion request needs ISO dates."""
    payload: dict[str, Any] = {
        "field_id": UUID_STRING,
        "start_date": "01-11-2026",
        "end_date": "2026-11-02",
    }
    response = fires_client.post("/api/v1/ingestion/firms", json=payload)

    assert response.status_code == 422


def test_firms_ingestion_rejects_an_unknown_product(fires_client: TestClient) -> None:
    """Only documented FIRMS products may be requested."""
    payload: dict[str, Any] = {
        "field_id": UUID_STRING,
        "start_date": "2026-11-01",
        "end_date": "2026-11-02",
        "product": "MODIS_999",
    }
    response = fires_client.post("/api/v1/ingestion/firms", json=payload)

    assert response.status_code == 422
    assert "unknown FIRMS product" in _message(response)


def test_firms_ingestion_rejects_a_window_longer_than_five_days(
    fires_client: TestClient,
) -> None:
    """The FIRMS area service accepts at most five days per request."""
    payload: dict[str, Any] = {
        "field_id": UUID_STRING,
        "start_date": "2026-11-01",
        "end_date": "2026-11-20",
    }
    response = fires_client.post("/api/v1/ingestion/firms", json=payload)

    assert response.status_code == 422
    assert "at most 5 days" in _message(response)


def test_fire_endpoints_require_authentication(anonymous_client: TestClient) -> None:
    """No fire endpoint works without a token."""
    for path in (
        "/api/v1/fires",
        f"/api/v1/fires/{UUID_STRING}",
        "/api/v1/fire-alerts",
        f"/api/v1/farms/{UUID_STRING}/fires",
        f"/api/v1/farms/{UUID_STRING}/fire-alerts",
    ):
        response = anonymous_client.get(path)
        assert response.status_code == 401, path


def test_detection_detail_rejects_a_malformed_identifier(fires_client: TestClient) -> None:
    """The detection identifier must be a UUID."""
    response = fires_client.get("/api/v1/fires/not-a-uuid")

    assert response.status_code == 422


def test_farm_related_reads_reject_a_malformed_farm_identifier(
    fires_client: TestClient,
) -> None:
    """The farm identifier must be a UUID."""
    response = fires_client.get("/api/v1/farms/not-a-uuid/fires")

    assert response.status_code == 422


def test_pagination_parameters_are_validated(fires_client: TestClient) -> None:
    """A negative limit or offset is a client error."""
    assert fires_client.get("/api/v1/fires?limit=0").status_code == 422
    assert fires_client.get("/api/v1/fires?offset=-1").status_code == 422


def _detection_row() -> SimpleNamespace:
    moment = datetime(2026, 11, 1, 13, 45, tzinfo=UTC)
    return SimpleNamespace(
        id=uuid.uuid4(),
        dataset_id=uuid.uuid4(),
        provider="NASA_FIRMS",
        product_code="MODIS_SP",
        satellite="AQUA_MA_MODIS",
        instrument="MODIS",
        collection="MODIS_SP",
        latitude=20.05,
        longitude=78.05,
        acquired_at=moment,
        ingested_at=moment,
        confidence="nominal",
        confidence_raw="nominal",
        brightness=320.4,
        brightness_uncertainty=5.0,
        frp=12.5,
        version=None,
        day_night="D",
        source_id="source-id",
        units={"frp": "MW"},
        quality_flags={},
    )


def test_farm_nearby_detections_report_total_and_page(
    fires_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The farm nearby route reports the true total instead of the page length."""
    captured: dict[str, Any] = {}
    row = DetectionDistance(detection=_detection_row(), distance_m=1200.0, inside_field=False)

    def fake_list_near_farm(self: object, **kwargs: Any) -> tuple[list[DetectionDistance], int]:
        captured.update(kwargs)
        return [row], 5

    monkeypatch.setattr(FireDetectionService, "list_near_farm", fake_list_near_farm)

    response = fires_client.get(f"/api/v1/farms/{UUID_STRING}/fires?limit=1&offset=2")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 5
    assert len(body["items"]) == 1
    assert body["items"][0]["distance_m"] == 1200.0
    assert captured["limit"] == 1
    assert captured["offset"] == 2
    assert captured["radius_m"] == 25_000.0
