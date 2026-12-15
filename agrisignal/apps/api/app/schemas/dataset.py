"""Dataset response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DatasetResponse(BaseModel):
    """Public representation of a registered external dataset."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: str
    dataset_code: str
    name: str
    description: str | None
    spatial_resolution: float | None
    temporal_resolution: str | None
    units: dict[str, str] | None
    documentation_url: str | None
    license_information: str
    enabled: bool
    created_at: datetime
