"""DB-less contract tests for the ingestion request routes."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import cast
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_db
from app.db.models.ingestion import IngestionJob
from app.db.models.user import User
from app.services.fires import FirmsIngestionService
from app.services.ingestion import IngestionService, RequestedJob
from ingestion import tasks as ingestion_tasks

UUID_STRING = "00000000-0000-0000-0000-0000000000e1"


def _job(status: str, attempt_count: int) -> IngestionJob:
    """Build an unpersisted job with the attributes the response schema reads."""
    return IngestionJob(
        id=uuid.uuid4(),
        provider="NASA_POWER",
        job_type="power_daily_point",
        status=status,
        idempotency_key=f"key-{uuid.uuid4().hex}",
        field_id=uuid.UUID(UUID_STRING),
        requested_start=datetime(2026, 1, 1, tzinfo=UTC),
        requested_end=datetime(2026, 1, 2, tzinfo=UTC),
        requested_parameters={"variables": ["T2M"]},
        attempt_count=attempt_count,
        max_attempts=3,
    )


@pytest.fixture()
def ingestion_client(client: TestClient) -> Iterator[TestClient]:
    """An authenticated client whose database dependency is inert."""
    app = cast(FastAPI, client.app)
    user = User(
        id=uuid.UUID(UUID_STRING),
        email="ingestion-contract@example.test",
        password_hash="not-used-by-this-fixture",
        display_name="Ingestion Contract",
        preferred_language="en",
        is_active=True,
    )

    def _inert_session() -> Iterator[object]:
        yield object()

    app.dependency_overrides[get_db] = _inert_session
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        yield client
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    ("status", "attempt_count"),
    [("succeeded", 1), ("running", 1), ("failed", 3), ("pending", 0)],
)
def test_duplicate_power_request_does_not_enqueue_the_task_again(
    ingestion_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    status: str,
    attempt_count: int,
) -> None:
    """A reused job is returned as-is; only a new job reaches the queue."""
    existing = _job(status, attempt_count)
    monkeypatch.setattr(
        IngestionService,
        "request_power_ingestion",
        lambda self, **kwargs: RequestedJob(job=existing, created=False),
    )
    enqueue = Mock()
    monkeypatch.setattr(ingestion_tasks, "ingest_power_daily", enqueue)

    response = ingestion_client.post(
        "/api/v1/ingestion/power",
        json={
            "field_id": UUID_STRING,
            "start_date": "2026-01-01",
            "end_date": "2026-01-02",
        },
    )

    assert response.status_code == 202
    assert response.json()["id"] == str(existing.id)
    enqueue.assert_not_called()


def test_new_power_request_is_enqueued(
    ingestion_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A freshly created job is handed to the Huey task."""
    fresh = _job("pending", 0)
    monkeypatch.setattr(
        IngestionService,
        "request_power_ingestion",
        lambda self, **kwargs: RequestedJob(job=fresh, created=True),
    )
    enqueue = Mock()
    monkeypatch.setattr(ingestion_tasks, "ingest_power_daily", enqueue)

    response = ingestion_client.post(
        "/api/v1/ingestion/power",
        json={
            "field_id": UUID_STRING,
            "start_date": "2026-01-01",
            "end_date": "2026-01-02",
        },
    )

    assert response.status_code == 202
    enqueue.assert_called_once_with(str(fresh.id))


def test_duplicate_firms_request_does_not_enqueue_the_task_again(
    ingestion_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A completed FIRMS job is returned without another provider call."""
    existing = _job("succeeded", 1)
    monkeypatch.setattr(
        FirmsIngestionService,
        "request_ingestion",
        lambda self, **kwargs: RequestedJob(job=existing, created=False),
    )
    enqueue = Mock()
    monkeypatch.setattr(ingestion_tasks, "ingest_firms_area", enqueue)

    response = ingestion_client.post(
        "/api/v1/ingestion/firms",
        json={
            "field_id": UUID_STRING,
            "start_date": "2026-01-01",
            "end_date": "2026-01-02",
        },
    )

    assert response.status_code == 202
    enqueue.assert_not_called()


def test_new_firms_request_is_enqueued(
    ingestion_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A freshly created FIRMS job is handed to the Huey task."""
    fresh = _job("pending", 0)
    monkeypatch.setattr(
        FirmsIngestionService,
        "request_ingestion",
        lambda self, **kwargs: RequestedJob(job=fresh, created=True),
    )
    enqueue = Mock()
    monkeypatch.setattr(ingestion_tasks, "ingest_firms_area", enqueue)

    response = ingestion_client.post(
        "/api/v1/ingestion/firms",
        json={
            "field_id": UUID_STRING,
            "start_date": "2026-01-01",
            "end_date": "2026-01-02",
        },
    )

    assert response.status_code == 202
    enqueue.assert_called_once_with(str(fresh.id))
