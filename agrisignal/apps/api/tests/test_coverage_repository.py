"""Unit tests for coverage accumulation (no database required)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

from app.db.repositories.datasets import (
    CoverageRepository,
    merge_temporal_window,
)


def _dt(day: int) -> datetime:
    return datetime(2026, 1, day, tzinfo=UTC)


def test_temporal_windows_are_unioned_not_overwritten() -> None:
    """A second field's window extends the dataset coverage instead of replacing it."""
    start, end, status, count = merge_temporal_window(
        existing_start=_dt(1),
        existing_end=_dt(2),
        existing_status="complete",
        existing_count=24,
        start_at=_dt(2),
        end_at=_dt(4),
        status="complete",
        actual_count=24,
    )

    assert (start, end) == (_dt(1), _dt(4))
    assert status == "complete"
    assert count == 48


def test_disjoint_temporal_windows_are_marked_gappy() -> None:
    """A hole between two ingestion windows is reported, not hidden."""
    start, end, status, count = merge_temporal_window(
        existing_start=_dt(1),
        existing_end=_dt(2),
        existing_status="complete",
        existing_count=12,
        start_at=_dt(10),
        end_at=_dt(11),
        status="complete",
        actual_count=12,
    )

    assert (start, end) == (_dt(1), _dt(11))
    assert status == "gappy"
    assert count == 24


def test_existing_gappy_status_is_preserved() -> None:
    """A later complete window never upgrades an already gappy dataset."""
    _, _, status, _ = merge_temporal_window(
        existing_start=_dt(1),
        existing_end=_dt(2),
        existing_status="gappy",
        existing_count=12,
        start_at=_dt(2),
        end_at=_dt(3),
        status="complete",
        actual_count=12,
    )
    assert status == "gappy"


def test_freshness_never_moves_backwards() -> None:
    """Re-ingesting older data keeps the newest observed timestamp."""
    existing = SimpleNamespace(
        dataset_id=uuid.uuid4(),
        variable="T2M",
        latest_observed_at=_dt(5),
        latest_ingested_at=_dt(6),
        status="fresh",
    )
    session = Mock()
    result = Mock()
    result.scalar_one_or_none.return_value = existing
    session.execute.return_value = result

    row = CoverageRepository(session).upsert_freshness(
        dataset_id=existing.dataset_id,
        variable="T2M",
        latest_observed_at=_dt(1),
        latest_ingested_at=_dt(2),
        status="fresh",
    )

    assert row.latest_observed_at == _dt(5)
    assert row.latest_ingested_at == _dt(6)
    session.add.assert_not_called()
