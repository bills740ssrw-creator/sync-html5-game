"""Contract tests for the health endpoints."""

from fastapi.testclient import TestClient


def test_liveness_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "AgriSignal API"
    assert body["version"]
    assert body["time"]


def test_readiness_reports_database_state_without_failing(client: TestClient) -> None:
    """Readiness must degrade gracefully whether or not a database is configured."""
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert body["version"]
    database = body["components"]["database"]
    assert database["status"] in {"ok", "degraded", "not_configured"}


def test_all_routes_live_under_versioned_prefix(client: TestClient) -> None:
    """The unversioned path must not exist; versioning starts at /api/v1."""
    assert client.get("/health/live").status_code == 404
    assert client.get("/api/v1/health/live").status_code == 200
