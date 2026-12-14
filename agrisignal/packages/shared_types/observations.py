"""Provenance types required on every external observation.

Architectural rule (AGENTS.md): any value that originates from an external
data source must carry source attribution, the observation timestamp, units
and quality information. These types make omitting provenance a type error
rather than a code-review finding.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import AnyUrl, BaseModel, ConfigDict, Field


class QualityFlag(StrEnum):
    """Coarse quality classification normalised across providers."""

    GOOD = "good"
    SUSPECT = "suspect"
    BAD = "bad"
    MISSING = "missing"


class SourceRef(BaseModel):
    """Attribution for an external dataset or provider."""

    model_config = ConfigDict(frozen=True)

    # Organisation operating the data source, e.g. "NASA", "Copernicus", "NOAA".
    provider: str = Field(min_length=1)
    # Dataset or product identifier, e.g. "GPM IMERG", "Sentinel-2 L2A", "ERA5-Land".
    dataset: str = Field(min_length=1)
    # Provider-specific collection/product version, where one exists.
    collection: str | None = None
    # Landing page of the dataset or its licence statement.
    landing_page: AnyUrl | None = None


class ObservationMetadata(BaseModel):
    """Provenance block attached to every ingested observation."""

    model_config = ConfigDict(frozen=True)

    source: SourceRef
    # UTC time the phenomenon was observed (NOT when it was processed).
    observed_at: datetime = Field(description="UTC instant the phenomenon occurred.")
    # UTC time the record entered the AgriSignal platform.
    ingested_at: datetime
    # Variable name -> unit symbol, e.g. {"precipitation_mm": "mm"}.
    # Every value AgriSignal stores or displays must declare its unit.
    units: dict[str, str] = Field(min_length=1)
    quality: QualityFlag
    # Provider-native quality control value, when available (e.g. MODIS QC bits).
    native_quality: str | None = None
