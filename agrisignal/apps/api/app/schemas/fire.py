"""Fire detection and fire alert response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class FireDetectionResponse(BaseModel):
    """Public representation of one fire detection.

    A detection is the *location of a satellite pixel classified as fire*.
    It is not a fire perimeter and it does not say anything about the field
    it may be near.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    provider: str
    product_code: str
    satellite: str
    instrument: str
    collection: str
    latitude: float
    longitude: float
    acquired_at: datetime
    ingested_at: datetime
    confidence: str | None
    confidence_raw: str | None
    brightness: float | None
    brightness_uncertainty: float | None
    frp: float | None
    version: str | None
    day_night: str | None
    source_id: str
    units: dict | None
    quality_flags: dict | None


class FireDetectionDetailResponse(FireDetectionResponse):
    """One detection with its full provenance."""

    provenance: dict


class NearbyDetectionResponse(BaseModel):
    """A detection together with its distance to the queried field."""

    detection: FireDetectionResponse
    distance_m: float
    distance_km: float
    inside_field: bool


class FireAlertResponse(BaseModel):
    """One fire-proximity alert.

    The alert states that a detection was observed within the threshold of a
    field. It never states that the field is burning.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    field_id: UUID
    farm_id: UUID
    nearest_detection_id: UUID
    alert_type: str
    distance_m: float
    distance_km: float | None = None
    threshold_m: float
    confidence: str | None
    detection_age_hours: float
    detection_count: int
    status: str
    window_start: datetime
    window_end: datetime
    triggered_at: datetime
    expires_at: datetime
    evidence: dict


class FirmsIngestionRequest(BaseModel):
    """Request a NASA FIRMS ingestion for the area around one field."""

    field_id: UUID
    start_date: str = Field(
        description="First day of the requested window (YYYY-MM-DD), inclusive."
    )
    end_date: str = Field(description="Last day of the requested window (YYYY-MM-DD), inclusive.")
    product: str | None = Field(
        default=None,
        description=(
            "FIRMS product code, e.g. MODIS_SP or VIIRS_SNPP_NRT. "
            "Defaults to AGRISIGNAL_FIRMS_DEFAULT_PRODUCT."
        ),
        max_length=64,
    )
    radius_km: float = Field(
        default=25.0,
        gt=0,
        le=500,
        description="Radius of the queried area around the field centroid.",
    )
