"""Ownership isolation tests (no database required).

Private data is scoped in SQL, not checked afterwards: the repositories build
owner-scoped statements and the services turn "no row" into a 404. These tests
compile the statements the repositories produce and assert that the owner
constraint really is part of the query, so a dropped filter cannot pass
silently.
"""

from __future__ import annotations

import uuid
from typing import Any, cast

import pytest
from sqlalchemy import Select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.repositories.datasets import ObservationRepository
from app.db.repositories.farms import FarmRepository, FieldRepository
from app.services.farms import CropCycleService, FarmService, FieldService

OWNER_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
OTHER_OWNER_ID = uuid.UUID("22222222-2222-2222-2222-222222222222")
FARM_ID = uuid.UUID("33333333-3333-3333-3333-333333333333")
FIELD_ID = uuid.UUID("44444444-4444-4444-4444-444444444444")


class _EmptyResult:
    """A result object that behaves like an empty query result."""

    def scalar_one_or_none(self) -> None:
        return None

    def scalar_one(self) -> int:
        return 0

    def scalars(self) -> list[Any]:
        return []


class _CapturingSession:
    """Captures the statements a repository executes."""

    def __init__(self) -> None:
        self.statements: list[Select[Any]] = []

    def execute(self, statement: Select[Any]) -> _EmptyResult:
        self.statements.append(statement)
        return _EmptyResult()


def _sql(statement: Select[Any]) -> str:
    """Compile a statement for PostgreSQL with literal values."""
    return str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )


def test_farm_read_is_scoped_to_the_owner() -> None:
    """A farm is selected by id *and* owner."""
    session = _CapturingSession()
    repository = FarmRepository(cast(Session, session))

    assert repository.get_owned(FARM_ID, OWNER_ID) is None

    sql = _sql(session.statements[0])
    assert "owner_id" in sql
    assert str(OWNER_ID) in sql
    assert str(FARM_ID) in sql


def test_field_read_joins_the_owning_farm() -> None:
    """A field is reachable only through the farm that owns it."""
    session = _CapturingSession()
    repository = FieldRepository(cast(Session, session))

    assert repository.get_owned(FIELD_ID, OWNER_ID) is None

    sql = _sql(session.statements[0])
    assert "JOIN farms" in sql
    assert "owner_id" in sql
    assert str(OWNER_ID) in sql


def test_crop_cycle_reads_are_guarded_by_the_owning_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A crop cycle is only reachable through a field the caller owns."""
    session = _CapturingSession()
    service = CropCycleService(cast(Session, session))
    monkeypatch.setattr(service, "_fields", _StubRepository(None))

    with pytest.raises(NotFoundError):
        service.list(field_id=FIELD_ID, owner_id=OWNER_ID, limit=10, offset=0)


def test_observation_list_exposes_only_own_field_data() -> None:
    """Field observations are owner-scoped; field-less ones stay public."""
    session = _CapturingSession()
    repository = ObservationRepository(cast(Session, session))

    repository.list_for_owner(OWNER_ID, limit=10, offset=0)

    sql = _sql(session.statements[0])
    assert "field_id IS NULL" in sql
    assert "owner_id" in sql
    assert str(OWNER_ID) in sql


def test_farm_service_reports_a_foreign_farm_as_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A farm owned by somebody else is reported as missing, never as forbidden."""
    session = _CapturingSession()
    service = FarmService(cast(Session, session))
    monkeypatch.setattr(service, "_farms", _StubRepository(None))

    with pytest.raises(NotFoundError):
        service.get(farm_id=FARM_ID, owner_id=OWNER_ID)


def test_field_service_reports_a_foreign_field_as_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _CapturingSession()
    service = FieldService(cast(Session, session))
    monkeypatch.setattr(service, "_fields", _StubRepository(None))

    with pytest.raises(NotFoundError):
        service.get(field_id=FIELD_ID, owner_id=OWNER_ID)


def test_crop_cycle_service_reports_a_foreign_cycle_as_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _CapturingSession()
    service = CropCycleService(cast(Session, session))
    monkeypatch.setattr(service, "_fields", _StubRepository(None))

    with pytest.raises(NotFoundError):
        service.create(
            field_id=FIELD_ID,
            owner_id=OWNER_ID,
            crop_code="SYNTHETIC_CROP",
        )


class _StubRepository:
    """Repository stand-in that always returns "not found"."""

    def __init__(self, value: Any) -> None:
        self.value = value

    def get_owned(self, *_args: Any, **_kwargs: Any) -> Any:
        return self.value

    def get_owned_for_owner(self, *_args: Any, **_kwargs: Any) -> Any:
        return self.value
