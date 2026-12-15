"""Tests for the worker entry point.

The worker is the process an operator starts by hand, so its command line and
its consumer lifecycle are part of the contract. The tests use a fake consumer
so nothing is enqueued and no database is needed.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import Mock

import pytest

from ingestion import main as worker_main


def test_parse_args_defaults_to_the_continuous_worker() -> None:
    """Without a flag the worker keeps running."""
    args = worker_main.parse_args([])
    assert args.once is False
    assert args.check is False


def test_parse_args_recognises_once_and_check() -> None:
    """Both operational flags are parsed."""
    assert worker_main.parse_args(["--once"]).once is True
    assert worker_main.parse_args(["--check"]).check is True


def test_check_mode_verifies_the_queue_and_exits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--check`` only verifies the connection; it never starts a consumer."""
    monkeypatch.setattr(worker_main, "ensure_queue_ready", lambda _huey: None)
    consumer = Mock()
    monkeypatch.setattr(worker_main.huey, "create_consumer", lambda **_kwargs: consumer)

    assert worker_main.main(["--check"]) == 0

    consumer.start.assert_not_called()
    consumer.run.assert_not_called()


def test_continuous_mode_runs_the_consumer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without ``--once`` the worker runs the consumer until it is stopped."""
    monkeypatch.setattr(worker_main, "ensure_queue_ready", lambda _huey: None)
    consumer = Mock()
    monkeypatch.setattr(worker_main.huey, "create_consumer", lambda **_kwargs: consumer)

    assert worker_main.main([]) == 0

    consumer.run.assert_called_once()
    consumer.start.assert_not_called()


def test_once_mode_drains_the_queue_and_stops_the_consumer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--once`` starts the consumer, waits for an empty queue and stops it."""
    monkeypatch.setattr(worker_main, "ensure_queue_ready", lambda _huey: None)
    consumer = Mock()
    monkeypatch.setattr(worker_main.huey, "create_consumer", lambda **_kwargs: consumer)
    monkeypatch.setattr(worker_main.huey, "pending_count", lambda: 0)
    monkeypatch.setattr(worker_main, "POLL_INTERVAL_SECONDS", 0.0)

    assert worker_main.main(["--once"]) == 0

    consumer.start.assert_called_once()
    consumer.stop.assert_called_once_with(graceful=True)
    consumer.run.assert_not_called()


def test_worker_reports_an_unavailable_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    """A queue that cannot be reached is reported as a failure, not a crash."""

    def _boom(_huey: Any) -> None:
        raise RuntimeError("no database url")

    monkeypatch.setattr(worker_main, "ensure_queue_ready", _boom)

    assert worker_main.main([]) == 1


def test_consumer_is_created_in_thread_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """Process mode does not work on Windows, so the thread mode is pinned."""
    monkeypatch.setattr(worker_main, "ensure_queue_ready", lambda _huey: None)
    created: dict[str, Any] = {}

    def _create(**kwargs: Any) -> Mock:
        created.update(kwargs)
        return Mock()

    monkeypatch.setattr(worker_main.huey, "create_consumer", _create)
    monkeypatch.setattr(worker_main.huey, "pending_count", lambda: 0)

    worker_main.main(["--once"])

    assert created == {"worker_type": "thread"}
