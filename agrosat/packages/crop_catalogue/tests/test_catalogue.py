"""CropRegistry contract tests."""

import pytest
from pydantic import ValidationError

from crop_catalogue import CropCategory, CropDefinition, CropRegistry


def _crop(key: str = "maize") -> CropDefinition:
    return CropDefinition(key=key, name="Maize", category=CropCategory.CEREAL)


def test_register_and_get() -> None:
    registry = CropRegistry()
    registry.register(_crop())
    assert registry.get("maize").name == "Maize"
    assert "maize" in registry
    assert len(registry) == 1


def test_duplicate_key_is_rejected() -> None:
    registry = CropRegistry()
    registry.register(_crop())
    with pytest.raises(ValueError, match="already registered"):
        registry.register(_crop())


def test_unknown_key_raises_descriptive_error() -> None:
    registry = CropRegistry()
    with pytest.raises(KeyError, match="unknown crop key"):
        registry.get("wheat")


def test_list_is_sorted_by_key() -> None:
    registry = CropRegistry()
    registry.register(_crop("maize"))
    registry.register(_crop("barley"))
    assert [crop.key for crop in registry.list()] == ["barley", "maize"]


def test_keys_must_be_stable_slugs() -> None:
    with pytest.raises(ValidationError):
        CropDefinition(key="Winter Wheat", name="Wheat", category=CropCategory.CEREAL)


def test_default_registry_is_empty_in_milestone_1() -> None:
    """Guards the scientific-integrity rule: no uncited agronomic data ships."""
    from crop_catalogue import default_registry

    assert len(default_registry) == 0
