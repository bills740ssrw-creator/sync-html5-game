"""Crop catalogue data structures and registry.

The registry is in-memory in Milestone 1; a database-backed catalogue
(`crops` table, see apps/api) takes over in a later milestone. Crop `key`
values are stable slugs (lowercase, snake_case) used across datasets and APIs
and must never be renamed once published.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class CropCategory(StrEnum):
    """Major crop categories the platform must support globally."""

    CEREAL = "cereal"
    LEGUME = "legume"
    OILSEED = "oilseed"
    VEGETABLE = "vegetable"
    FRUIT = "fruit"
    FIBRE = "fibre"
    TUBER = "tuber"
    FORAGE = "forage"
    OTHER = "other"


class CropDefinition(BaseModel):
    """A crop supported by the platform.

    Agronomic parameters (gdd_base_temp_c, kc_curve, stage thresholds, ...) are
    intentionally absent in Milestone 1. They will be added as separately
    versioned, source-cited records — never inline guesses.
    """

    model_config = ConfigDict(frozen=True)

    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description="Stable slug, e.g. 'maize'.")
    name: str = Field(min_length=1, description="Common English display name.")
    category: CropCategory


class CropRegistry:
    """In-memory registry with duplicate protection."""

    def __init__(self) -> None:
        self._crops: dict[str, CropDefinition] = {}

    def register(self, crop: CropDefinition) -> None:
        """Register a crop; raises on duplicate keys."""
        if crop.key in self._crops:
            raise ValueError(f"crop key already registered: {crop.key!r}")
        self._crops[crop.key] = crop

    def get(self, key: str) -> CropDefinition:
        """Return the crop for `key`; raises a descriptive KeyError."""
        try:
            return self._crops[key]
        except KeyError:
            raise KeyError(f"unknown crop key: {key!r}") from None

    def list(self) -> list[CropDefinition]:
        """Return all registered crops ordered by key."""
        return sorted(self._crops.values(), key=lambda crop: crop.key)

    def __contains__(self, key: object) -> bool:
        return key in self._crops

    def __len__(self) -> int:
        return len(self._crops)


#: Platform-wide registry. Empty in Milestone 1 by design — populated only
#: from verified sources in a later milestone.
default_registry = CropRegistry()
