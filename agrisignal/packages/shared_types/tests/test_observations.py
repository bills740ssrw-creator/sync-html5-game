"""Observation provenance contract tests: missing provenance must be a type error."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from shared_types.observations import (
    ObservationMetadata,
    QualityFlag,
    SourceRef,
)

NOW = datetime(2026, 12, 13, 12, 0, 0, tzinfo=UTC)


def _metadata_kwargs() -> dict[str, object]:
    return {
        "source": SourceRef(provider="NASA", dataset="GPM IMERG"),
        "observed_at": NOW,
        "ingested_at": NOW,
        "units": {"precipitation_mm": "mm"},
        "quality": QualityFlag.GOOD,
    }


def test_complete_provenance_is_accepted() -> None:
    metadata = ObservationMetadata(**_metadata_kwargs())  # type: ignore[arg-type]
    assert metadata.quality is QualityFlag.GOOD
    assert metadata.source.provider == "NASA"


def test_missing_units_is_rejected() -> None:
    kwargs = _metadata_kwargs()
    del kwargs["units"]
    with pytest.raises(ValidationError):
        ObservationMetadata(**kwargs)  # type: ignore[arg-type]


def test_empty_units_are_rejected() -> None:
    kwargs = _metadata_kwargs()
    kwargs["units"] = {}
    with pytest.raises(ValidationError):
        ObservationMetadata(**kwargs)  # type: ignore[arg-type]


def test_empty_provider_is_rejected() -> None:
    with pytest.raises(ValidationError):
        SourceRef(provider="", dataset="ERA5-Land")


def test_quality_flag_values() -> None:
    assert {flag.value for flag in QualityFlag} == {"good", "suspect", "bad", "missing"}
