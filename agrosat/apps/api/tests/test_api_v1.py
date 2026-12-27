"""DB-less contract tests for the versioned HTTP API."""

import uuid
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_db
from app.db.models.user import User
from app.main import create_app
from app.schemas.farm import FarmResponse
from app.schemas.field import FieldResponse

UUID_STRING = "00000000-0000-0000-0000-000000000001"

EXPECTED_PATHS = {
    "/api/v1/auth/register",
    "/api/v1/auth/login",
    "/api/v1/auth/me",
    "/api/v1/farms",
    "/api/v1/farms/{farm_id}",
    "/api/v1/farms/{farm_id}/fields",
    "/api/v1/fields/{field_id}",
    "/api/v1/fields/{field_id}/crop-cycles",
    "/api/v1/datasets",
    "/api/v1/datasets/{dataset_id}",
    "/api/v1/observations",
    "/api/v1/fields/{field_id}/observations",
    "/api/v1/coverage",
    "/api/v1/datasets/{dataset_id}/coverage",
    "/api/v1/ingestion/power",
    "/api/v1/ingestion/firms",
    "/api/v1/ingestion/jobs/{job_id}",
    "/api/v1/fires",
    "/api/v1/fires/{detection_id}",
    "/api/v1/fire-alerts",
    "/api/v1/farms/{farm_id}/fires",
    "/api/v1/farms/{farm_id}/fire-alerts",
}

VALID_BOUNDARY = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.0, 1.0], [1.0, 1.0], [0.0, 0.0]]],
}


def _route_paths(routes: Sequence[object], prefix: str = "") -> set[str]:
    """Collect route paths across FastAPI's current and legacy router layouts."""
    paths: set[str] = set()
    for route in routes:
        path = getattr(route, "path", None)
        if isinstance(path, str):
            paths.add(f"{prefix}{path}")
        original_router = getattr(route, "original_router", None)
        if original_router is not None:
            include_context = getattr(route, "include_context", None)
            nested_prefix = prefix + str(getattr(include_context, "prefix", ""))
            paths.update(_route_paths(original_router.routes, nested_prefix))
    return paths


@pytest.fixture()
def db_less_client(client: TestClient) -> Iterator[TestClient]:
    """Replace the database dependency with an inert session for contract tests."""

    def override_get_db() -> Iterator[object]:
        yield object()

    app = cast(FastAPI, client.app)
    app.dependency_overrides[get_db] = override_get_db
    try:
        yield client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def payload_client(db_less_client: TestClient) -> TestClient:
    """Authenticate the request without touching a database."""
    user = User(
        id=uuid.UUID(UUID_STRING),
        email="request-check@example.test",
        password_hash="not-used-by-this-fixture",
        display_name="Request Check",
        preferred_language="en",
        is_active=True,
    )
    app = cast(FastAPI, db_less_client.app)
    app.dependency_overrides[get_current_user] = lambda: user
    return db_less_client


def test_documented_endpoints_exist_under_api_v1(client: TestClient) -> None:
    """Every Milestone 2 endpoint is mounted below the configured prefix."""
    app = cast(FastAPI, client.app)
    paths = _route_paths(app.routes)
    assert paths >= EXPECTED_PATHS
    assert all(path.startswith("/api/v1/") for path in EXPECTED_PATHS)


@pytest.mark.parametrize(
    ("method", "path", "json_body"),
    [
        ("GET", "/api/v1/auth/me", None),
        ("GET", "/api/v1/datasets", None),
        ("GET", f"/api/v1/datasets/{UUID_STRING}", None),
        ("GET", "/api/v1/coverage", None),
        ("GET", f"/api/v1/datasets/{UUID_STRING}/coverage", None),
        ("POST", "/api/v1/farms", {"name": "Synthetic Farm", "country_code": "IN"}),
        ("GET", "/api/v1/farms", None),
        ("GET", f"/api/v1/farms/{UUID_STRING}", None),
        ("PATCH", f"/api/v1/farms/{UUID_STRING}", {"name": "Updated Synthetic Farm"}),
        ("DELETE", f"/api/v1/farms/{UUID_STRING}", None),
        (
            "POST",
            f"/api/v1/farms/{UUID_STRING}/fields",
            {"name": "Synthetic Field", "boundary": VALID_BOUNDARY, "area": 1.5},
        ),
        ("GET", f"/api/v1/farms/{UUID_STRING}/fields", None),
        ("GET", f"/api/v1/fields/{UUID_STRING}", None),
        (
            "POST",
            f"/api/v1/fields/{UUID_STRING}/crop-cycles",
            {"crop_code": "SYNTHETIC_CROP"},
        ),
        ("GET", f"/api/v1/fields/{UUID_STRING}/crop-cycles", None),
        ("GET", "/api/v1/observations", None),
        ("GET", f"/api/v1/fields/{UUID_STRING}/observations", None),
        ("GET", "/api/v1/fires", None),
        ("GET", f"/api/v1/fires/{UUID_STRING}", None),
        ("GET", "/api/v1/fire-alerts", None),
        ("GET", f"/api/v1/farms/{UUID_STRING}/fires", None),
        ("GET", f"/api/v1/farms/{UUID_STRING}/fire-alerts", None),
        (
            "POST",
            "/api/v1/ingestion/power",
            {
                "field_id": UUID_STRING,
                "start_date": "2026-01-01",
                "end_date": "2026-01-02",
            },
        ),
        (
            "POST",
            "/api/v1/ingestion/firms",
            {
                "field_id": UUID_STRING,
                "start_date": "2026-01-01",
                "end_date": "2026-01-02",
            },
        ),
        ("GET", f"/api/v1/ingestion/jobs/{UUID_STRING}", None),
    ],
)
def test_protected_endpoints_reject_missing_token(
    db_less_client: TestClient,
    method: str,
    path: str,
    json_body: dict[str, Any] | None,
) -> None:
    """Protected endpoints never proceed without authentication."""
    response = db_less_client.request(method, path, json=json_body)
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("method", "path", "json_body"),
    [
        ("GET", "/api/v1/auth/me", None),
        ("GET", "/api/v1/datasets", None),
        ("GET", f"/api/v1/datasets/{UUID_STRING}", None),
        ("GET", "/api/v1/coverage", None),
        ("GET", f"/api/v1/datasets/{UUID_STRING}/coverage", None),
        ("POST", "/api/v1/farms", {"name": "Synthetic Farm", "country_code": "IN"}),
        ("GET", "/api/v1/farms", None),
        ("GET", f"/api/v1/farms/{UUID_STRING}", None),
        ("PATCH", f"/api/v1/farms/{UUID_STRING}", {"name": "Updated Synthetic Farm"}),
        ("DELETE", f"/api/v1/farms/{UUID_STRING}", None),
        (
            "POST",
            f"/api/v1/farms/{UUID_STRING}/fields",
            {"name": "Synthetic Field", "boundary": VALID_BOUNDARY, "area": 1.5},
        ),
        ("GET", f"/api/v1/farms/{UUID_STRING}/fields", None),
        ("GET", f"/api/v1/fields/{UUID_STRING}", None),
        (
            "POST",
            f"/api/v1/fields/{UUID_STRING}/crop-cycles",
            {"crop_code": "SYNTHETIC_CROP"},
        ),
        ("GET", f"/api/v1/fields/{UUID_STRING}/crop-cycles", None),
        ("GET", "/api/v1/observations", None),
        ("GET", f"/api/v1/fields/{UUID_STRING}/observations", None),
        ("GET", "/api/v1/fires", None),
        ("GET", f"/api/v1/fires/{UUID_STRING}", None),
        ("GET", "/api/v1/fire-alerts", None),
        ("GET", f"/api/v1/farms/{UUID_STRING}/fires", None),
        ("GET", f"/api/v1/farms/{UUID_STRING}/fire-alerts", None),
        (
            "POST",
            "/api/v1/ingestion/power",
            {
                "field_id": UUID_STRING,
                "start_date": "2026-01-01",
                "end_date": "2026-01-02",
            },
        ),
        (
            "POST",
            "/api/v1/ingestion/firms",
            {
                "field_id": UUID_STRING,
                "start_date": "2026-01-01",
                "end_date": "2026-01-02",
            },
        ),
        ("GET", f"/api/v1/ingestion/jobs/{UUID_STRING}", None),
    ],
)
def test_protected_endpoints_reject_malformed_token(
    db_less_client: TestClient,
    method: str,
    path: str,
    json_body: dict[str, Any] | None,
) -> None:
    """A syntactically present but invalid bearer token is rejected."""
    response = db_less_client.request(
        method,
        path,
        json=json_body,
        headers={"Authorization": "Bearer not-a-token"},
    )
    assert response.status_code == 401


def test_authentication_failure_uses_error_envelope_and_bearer_challenge(
    db_less_client: TestClient,
) -> None:
    """Authentication failures share the API error envelope and challenge header."""
    response = db_less_client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == "unauthorized"


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/datasets",
        "/api/v1/coverage",
    ],
)
def test_unauthenticated_catalogue_requests_use_error_envelope(
    db_less_client: TestClient,
    path: str,
) -> None:
    """Catalogue inventory is authenticated and uses the shared error envelope."""
    response = db_less_client.get(path)
    assert response.status_code == 401
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == "unauthorized"


def test_register_rejects_invalid_email_and_short_password(db_less_client: TestClient) -> None:
    """Registration input is validated before the service is called."""
    response = db_less_client.post(
        "/api/v1/auth/register",
        json={
            "email": "nope",
            "password": "short",
            "display_name": "Synthetic User",
        },
    )
    assert response.status_code == 422


def test_farm_rejects_invalid_country_code(payload_client: TestClient) -> None:
    """Country codes are validated at the HTTP boundary."""
    response = payload_client.post(
        "/api/v1/farms",
        json={"name": "Synthetic Farm", "country_code": "XYZ"},
    )
    assert response.status_code == 422


def test_field_rejects_non_positive_area(payload_client: TestClient) -> None:
    """Field area must be strictly positive."""
    response = payload_client.post(
        f"/api/v1/farms/{UUID_STRING}/fields",
        json={
            "name": "Synthetic Field",
            "boundary": VALID_BOUNDARY,
            "area": 0,
        },
    )
    assert response.status_code == 422


def test_validation_error_uses_documented_envelope(db_less_client: TestClient) -> None:
    """Schema failures use the same error shape as service failures."""
    response = db_less_client.post(
        "/api/v1/auth/register",
        json={"email": "nope", "password": "short", "display_name": "Synthetic"},
    )
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["message"]
    assert body["error"]["details"]


def test_stored_geometries_are_returned_in_longitude_first_order() -> None:
    """Pin the ORM-to-API geometry conversion and its longitude-first axis order."""
    now = datetime.now(UTC)
    farm = SimpleNamespace(
        id=uuid.UUID(UUID_STRING),
        name="Synthetic Farm",
        country_code="IN",
        administrative_region=None,
        location="SRID=4326;POINT (2.5 1.5)",
        created_at=now,
        updated_at=now,
    )
    field = SimpleNamespace(
        id=uuid.UUID(UUID_STRING),
        farm_id=uuid.UUID(UUID_STRING),
        name="Synthetic Field",
        boundary="SRID=4326;POLYGON ((0 0, 0 1, 1 1, 0 0))",
        area=1.5,
        area_unit="ha",
        centroid="SRID=4326;POINT (0.5 0.5)",
        created_at=now,
        updated_at=now,
    )

    farm_response = FarmResponse.model_validate(farm)
    field_response = FieldResponse.model_validate(field)

    assert farm_response.location is not None
    assert farm_response.location.longitude == 2.5
    assert farm_response.location.latitude == 1.5
    assert field_response.boundary.type == "Polygon"
    assert field_response.boundary.coordinates == [[[0.0, 0.0], [0.0, 1.0], [1.0, 1.0], [0.0, 0.0]]]
    assert field_response.centroid.longitude == 0.5
    assert field_response.centroid.latitude == 0.5


def test_openapi_document_builds_and_lists_v1_paths() -> None:
    """OpenAPI generation is part of the public contract and must not fail."""
    app = create_app()
    document = app.openapi()
    assert set(document["paths"]) >= EXPECTED_PATHS
    assert all(path.startswith("/api/v1/") for path in EXPECTED_PATHS)
