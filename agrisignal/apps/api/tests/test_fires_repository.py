"""Unit tests for fire-detection repository filters (no database required)."""

from __future__ import annotations

import uuid
from unittest.mock import Mock

from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.db.models.fire import FireDetection
from app.db.repositories.fires import (
    FireDetectionRepository,
    confidence_levels_at_or_above,
)


def _compiled(statement: object) -> str:
    compiled = statement.compile(  # type: ignore[attr-defined]
        dialect=postgresql.dialect(),
        compile_kwargs={"literal_binds": True},
    )
    return str(compiled)


def test_confidence_levels_at_or_above_returns_ordered_levels() -> None:
    """A minimum confidence includes that level and every stronger level."""
    assert confidence_levels_at_or_above("low") == ("low", "nominal", "high")
    assert confidence_levels_at_or_above("nominal") == ("nominal", "high")
    assert confidence_levels_at_or_above("high") == ("high",)
    assert confidence_levels_at_or_above("unknown") == ()


def test_min_confidence_filter_includes_stronger_levels() -> None:
    """`min_confidence=nominal` matches nominal and high, not only nominal."""
    statement = FireDetectionRepository._apply_filters(  # noqa: SLF001
        select(FireDetection),
        bbox=None,
        product_code=None,
        min_confidence="nominal",
        acquired_after=None,
        acquired_before=None,
    )

    assert "fire_detections.confidence IN ('nominal', 'high')" in _compiled(statement)


def test_near_field_min_confidence_filter_includes_stronger_levels() -> None:
    """The nearby query applies the same minimum-confidence semantics."""
    session = Mock()
    result = Mock()
    result.all.return_value = []
    session.execute.return_value = result

    FireDetectionRepository(session).list_near_field(
        field_id=uuid.uuid4(),
        radius_m=1000.0,
        min_confidence="low",
    )

    statement = session.execute.call_args.args[0]
    assert "fire_detections.confidence IN ('low', 'nominal', 'high')" in _compiled(statement)
