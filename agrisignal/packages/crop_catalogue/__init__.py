"""Crop catalogue: configuration data describing supported crops.

Milestone 1 ships the *structure* only. Agronomic parameters — thermal base
temperatures, stage definitions, crop coefficient curves — are deliberately
NOT seeded here: they must come from cited, verifiable sources (FAO
publications, university extension services) in a later milestone, as set out
in docs/AGRICULTURAL_MODELS.md. Fabricating plausible-looking numbers is
prohibited.
"""

from crop_catalogue.catalogue import (
    CropCategory,
    CropDefinition,
    CropRegistry,
    default_registry,
)

__all__ = ["CropCategory", "CropDefinition", "CropRegistry", "default_registry"]
