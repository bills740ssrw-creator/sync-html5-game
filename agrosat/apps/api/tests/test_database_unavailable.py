"""A dead database must answer with the 503 error envelope, not a bare 500.

Audit finding H1: connection failures raised inside a request escaped
`error_handlers.py` and surfaced as `500 Internal Server Error` with no
envelope, breaking the contract in docs/API.md §3.
"""

from collections.abc import Iterator
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.exc import InterfaceError, OperationalError

from app.api.deps import get_db
from app.main import create_app


class _DeadSession:
    """A session that fails exactly like one pointed at a stopped PostgreSQL."""

    def execute(self, *_args: Any, **_kwargs: Any) -> Any:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    def close(self) -> None:
        """Nothing to release."""


class _BrokenWireSession:
    """A session whose connection dropped mid-flight."""

    def execute(self, *_args: Any, **_kwargs: Any) -> Any:
        raise InterfaceError("SELECT 1", {}, Exception("connection lost"))

    def close(self) -> None:
        """Nothing to release."""


def _client_with(session: object) -> TestClient:
    app = create_app()

    def _override() -> Iterator[object]:
        yield session

    app.dependency_overrides[get_db] = _override
    return TestClient(app)


def test_database_outage_returns_a_503_envelope() -> None:
    client = _client_with(_DeadSession())

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "farmer@example.test", "password": "password123"},
    )

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "service_unavailable"
    assert "database" in body["error"]["message"].lower()
    assert "connection refused" not in response.text


def test_dropped_connection_returns_a_503_envelope() -> None:
    client = _client_with(_BrokenWireSession())

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "farmer@example.test", "password": "password123"},
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"
