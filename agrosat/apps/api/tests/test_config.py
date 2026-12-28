"""Configuration loading tests (environment variable handling)."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings, _find_dotenv


def _settings(**overrides: Any) -> Settings:
    """Build `Settings` without reading any `.env` file.

    `_env_file` is a pydantic-settings init kwarg that is not part of the
    generated type signature, hence the narrow ignore.
    """
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def test_env_prefix_is_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGROSAT_LOG_LEVEL", "warning")
    settings = _settings()
    assert settings.log_level == "WARNING"


def test_invalid_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGROSAT_LOG_LEVEL", "NOPE")
    with pytest.raises(ValidationError):
        _settings()


def test_database_url_is_optional(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app must import and serve health endpoints without a database URL."""
    # The test states its own premise: an ambient database URL in the
    # environment (a developer machine or CI) must not change the outcome.
    monkeypatch.delenv("AGROSAT_DATABASE_URL", raising=False)
    settings = _settings()
    assert settings.database_url is None


def test_cors_origins_parse_from_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGROSAT_CORS_ORIGINS", '["https://agrosat.example"]')
    settings = _settings()
    assert settings.cors_origins == ["https://agrosat.example"]


def test_default_api_prefix_is_versioned() -> None:
    settings = _settings()
    assert settings.api_v1_prefix == "/api/v1"


def test_dotenv_path_is_resolved_from_source_tree_not_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The root .env must be found regardless of the working directory (audit H1)."""
    monkeypatch.chdir(tmp_path)  # simulate running from anywhere (e.g. apps/api)
    resolved = Path(_find_dotenv()).resolve()
    assert resolved.name == ".env"
    assert (resolved.parent / "pyproject.toml").is_file(), (
        "_find_dotenv must land on the repository root"
    )


def test_dotenv_is_found_when_running_from_a_subdirectory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The documented `cd apps/api` workflow must still load the root `.env`."""
    nested = tmp_path / "apps" / "api"
    nested.mkdir(parents=True)
    monkeypatch.chdir(nested)
    resolved = Path(_find_dotenv()).resolve()
    pyproject = resolved.parent / "pyproject.toml"
    assert pyproject.is_file()
    assert 'name = "agrosat"' in pyproject.read_text(encoding="utf-8")


def test_production_rejects_missing_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGROSAT_ENV", "production")
    monkeypatch.delenv("AGROSAT_DATABASE_URL", raising=False)
    with pytest.raises(ValidationError, match="AGROSAT_DATABASE_URL"):
        _settings()


def test_production_rejects_development_default_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGROSAT_ENV", "production")
    monkeypatch.setenv(
        "AGROSAT_DATABASE_URL",
        "postgresql+psycopg://agrosat:agrosat@db:5432/agrosat",
    )
    with pytest.raises(ValidationError, match="password"):
        _settings()


def test_production_rejects_empty_or_username_equal_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGROSAT_ENV", "production")
    monkeypatch.setenv(
        "AGROSAT_DATABASE_URL",
        "postgresql+psycopg://agrosat@db:5432/agrosat",
    )
    with pytest.raises(ValidationError, match="password"):
        _settings()


def test_production_accepts_strong_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGROSAT_ENV", "production")
    monkeypatch.setenv(
        "AGROSAT_DATABASE_URL",
        "postgresql+psycopg://agri_app:S7rong-Passw0rd@db:5432/agrosat",
    )
    monkeypatch.setenv("AGROSAT_AUTH_SECRET", "a-strong-random-signing-key")
    settings = _settings()
    assert settings.database_url is not None


def test_production_requires_an_auth_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    """Token signing must never fall back to the development key in production."""
    monkeypatch.setenv("AGROSAT_ENV", "production")
    monkeypatch.setenv(
        "AGROSAT_DATABASE_URL",
        "postgresql+psycopg://agri_app:S7rong-Passw0rd@db:5432/agrosat",
    )
    monkeypatch.delenv("AGROSAT_AUTH_SECRET", raising=False)
    with pytest.raises(ValidationError, match="AGROSAT_AUTH_SECRET"):
        _settings()


def test_production_rejects_wildcard_cors_origins(monkeypatch: pytest.MonkeyPatch) -> None:
    """docs/API.md §3 promises no CORS wildcard in production; enforce it."""
    monkeypatch.setenv("AGROSAT_ENV", "production")
    monkeypatch.setenv(
        "AGROSAT_DATABASE_URL",
        "postgresql+psycopg://agri_app:S7rong-Passw0rd@db:5432/agrosat",
    )
    monkeypatch.setenv("AGROSAT_AUTH_SECRET", "a-strong-random-signing-key")
    monkeypatch.setenv("AGROSAT_CORS_ORIGINS", '["*"]')
    with pytest.raises(ValidationError, match="CORS"):
        _settings()


def test_production_rejects_the_development_auth_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGROSAT_ENV", "production")
    monkeypatch.setenv(
        "AGROSAT_DATABASE_URL",
        "postgresql+psycopg://agri_app:S7rong-Passw0rd@db:5432/agrosat",
    )
    monkeypatch.setenv("AGROSAT_AUTH_SECRET", "dev-insecure-change-me")
    with pytest.raises(ValidationError, match="AGROSAT_AUTH_SECRET"):
        _settings()


def test_power_provider_settings_have_safe_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """The NASA POWER adapter talks to the official public endpoint by default."""
    settings = _settings()
    assert settings.power_base_url == "https://power.larc.nasa.gov"
    assert settings.power_community == "AG"
    assert settings.power_timeout_seconds > 0
    assert settings.power_max_retries >= 1
    assert settings.power_cache_ttl_seconds > 0
    assert settings.raster_storage_backend == "local"


def test_development_auth_secret_is_random_and_not_the_published_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without configuration, development signs with an ephemeral random key."""
    monkeypatch.delenv("AGROSAT_AUTH_SECRET", raising=False)
    first = _settings()
    second = _settings()

    assert first.effective_auth_secret != "dev-insecure-change-me"
    assert len(first.effective_auth_secret) >= 32
    # One key per process, so tokens stay valid across settings instances.
    assert first.effective_auth_secret == second.effective_auth_secret

    placeholder = _settings(auth_secret="dev-insecure-change-me")
    assert placeholder.effective_auth_secret == first.effective_auth_secret


def test_development_keeps_allow_weak_password(monkeypatch: pytest.MonkeyPatch) -> None:
    """The default password is fine outside production — that is its purpose."""
    monkeypatch.setenv("AGROSAT_ENV", "development")
    monkeypatch.setenv(
        "AGROSAT_DATABASE_URL",
        "postgresql+psycopg://agrosat:agrosat@localhost:5432/agrosat",
    )
    settings = _settings()
    assert settings.database_url is not None
