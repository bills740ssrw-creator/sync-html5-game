"""Configuration loading tests (environment variable handling)."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_env_prefix_is_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGRISIGNAL_LOG_LEVEL", "warning")
    settings = Settings(_env_file=None)
    assert settings.log_level == "WARNING"


def test_invalid_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGRISIGNAL_LOG_LEVEL", "NOPE")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_database_url_is_optional() -> None:
    """The app must import and serve health endpoints without a database URL."""
    settings = Settings(_env_file=None)
    assert settings.database_url is None


def test_cors_origins_parse_from_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGRISIGNAL_CORS_ORIGINS", '["https://agrisignal.example"]')
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ["https://agrisignal.example"]


def test_default_api_prefix_is_versioned() -> None:
    settings = Settings(_env_file=None)
    assert settings.api_v1_prefix == "/api/v1"
