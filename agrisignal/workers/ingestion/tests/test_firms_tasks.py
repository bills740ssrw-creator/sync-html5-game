"""Queue-policy tests for the independent NASA FIRMS task."""

from __future__ import annotations

import uuid
from unittest.mock import Mock

import pytest

from ingestion import tasks
from ingestion.providers.errors import ProviderAuthenticationError, ProviderTimeoutError

JOB_ID = uuid.uuid4()


def test_firms_task_is_registered_with_its_own_retry_policy() -> None:
    """FIRMS has a stable task name, retry count, backoff and timeout."""
    assert tasks.ingest_firms_area.name == "ingest_firms_area"
    assert tasks.ingest_firms_area.retries == 3
    assert tasks.ingest_firms_area.retry_delay == 15
    assert tasks.ingest_firms_area.task_class.default_retry_backoff == 2


def test_authentication_failure_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing or rejected MAP_KEY needs an operator, not three retries."""
    failure = Mock(side_effect=ProviderAuthenticationError("redacted authentication failure"))
    monkeypatch.setattr(tasks, "run_firms_ingestion", failure)

    outcome = tasks.ingest_firms_area.call_local(str(JOB_ID))

    assert outcome == {
        "job_id": str(JOB_ID),
        "status": "failed",
        "error_type": "ProviderAuthenticationError",
        "retried": False,
    }
    failure.assert_called_once_with(JOB_ID)


def test_transient_failure_is_reraised_for_huey(monkeypatch: pytest.MonkeyPatch) -> None:
    """Timeouts propagate so Huey applies the configured retry/backoff."""
    failure = Mock(side_effect=ProviderTimeoutError("timeout"))
    monkeypatch.setattr(tasks, "run_firms_ingestion", failure)

    with pytest.raises(ProviderTimeoutError):
        tasks.ingest_firms_area.call_local(str(JOB_ID))

    failure.assert_called_once_with(JOB_ID)
