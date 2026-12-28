"""Central application configuration.

All runtime configuration is loaded from environment variables (optionally from
a `.env` file during local development) via pydantic-settings. Secrets are
never hard-coded — see `.env.example` and docs/SECURITY.md.
"""

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

Environment = Literal["development", "test", "production"]

# Local default from .env.example / docker-compose.yml — must never reach a
# production database.
_DEVELOPMENT_DEFAULT_PASSWORD = "agrosat"

# Placeholder signing key shipped in `.env.example`; it is refused in production
# and never used at runtime because development falls back to a random secret.
_DEVELOPMENT_DEFAULT_AUTH_SECRET = "dev-insecure-change-me"


@lru_cache(maxsize=1)
def _ephemeral_dev_secret() -> str:
    """Return the per-process random signing key used outside production."""
    return secrets.token_urlsafe(48)


def _find_dotenv() -> str:
    """Locate the repository-root `.env` regardless of the process CWD.

    The documented quickstart runs `uvicorn` and `alembic` from `apps/api`, so
    a CWD-relative ".env" would silently miss the repository root file. We walk
    up from this source file to the directory containing `pyproject.toml`.
    For installs whose source is not the repository (e.g. a Docker image where
    the package lives in site-packages), no marker is found and the previous
    CWD-relative behaviour is kept — the container reads /opt/agrosat/.env.
    """
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return str(parent / ".env")
    return ".env"


class Settings(BaseSettings):
    """Application settings, sourced from `AGROSAT_*` environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="AGROSAT_",
        env_file=_find_dotenv(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Application ---------------------------------------------------------
    app_name: str = "AgroSat API"
    version: str = "0.1.0"
    env: Environment = "development"
    debug: bool = True
    log_level: str = "INFO"

    # --- HTTP API ------------------------------------------------------------
    api_v1_prefix: str = "/api/v1"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # --- Database ------------------------------------------------------------
    # Deliberately optional with no default: importing the application or
    # serving liveness probes must never require a database. Readiness checks
    # and migrations degrade with a clear message when it is missing.
    database_url: str | None = None
    db_echo: bool = False
    db_pool_size: int = 5
    db_max_overflow: int = 5

    # --- Authentication ------------------------------------------------------
    # Signing key for access tokens. Required in production; the development
    # placeholder is refused there.
    auth_secret: str | None = None
    auth_algorithm: str = "HS256"
    auth_token_ttl_minutes: int = 60 * 24
    # Per-client attempt windows for /auth/login and /auth/register
    # (app/core/rate_limit.py; documented in docs/SECURITY.md).
    auth_login_rate_limit_per_minute: int = Field(default=10, ge=1)
    auth_register_rate_limit_per_minute: int = Field(default=5, ge=1)

    # --- NASA POWER provider (ADR-003 provider abstraction) ------------------
    power_base_url: str = "https://power.larc.nasa.gov"
    power_community: str = "AG"
    power_timeout_seconds: float = 30.0
    power_max_retries: int = 3
    power_backoff_base_seconds: float = 1.0
    # NASA asks users not to hammer the public API; one request per two seconds
    # is the default client-side budget.
    power_rate_limit_per_second: float = 0.5
    power_cache_ttl_seconds: int = 60 * 60
    power_cache_dir: Path = Path("var/cache/power")
    power_user_agent: str = "AgroSat/0.1 (+https://agrosat.example)"

    # --- Raster storage (ADR-0008) ------------------------------------------
    raster_storage_backend: Literal["local", "object"] = "local"
    raster_storage_root: Path = Path("var/raster")

    # --- NASA FIRMS provider (active fire detections) ------------------------
    # FIRMS requires a free MAP_KEY. It is read from the environment only and
    # is never written to a log, an API response, a provenance record or the
    # filesystem cache; `repr=False` keeps it out of settings dumps.
    firms_base_url: str = "https://firms.modaps.eosdis.nasa.gov"
    firms_map_key: str | None = Field(default=None, repr=False)
    firms_timeout_seconds: float = 60.0
    firms_max_retries: int = 3
    firms_backoff_base_seconds: float = 2.0
    # FIRMS allows 5000 transactions per MAP_KEY per 10 minutes. AgroSat
    # stays far below that budget: a request every five seconds.
    firms_rate_limit_per_second: float = 0.2
    firms_cache_ttl_seconds: int = 60 * 60
    firms_cache_dir: Path = Path("var/cache/firms")
    firms_user_agent: str = "AgroSat/0.1 (+https://agrosat.example)"
    # Product used when a request does not name one (see the FIRMS adapter).
    firms_default_product: str = "VIIRS_SNPP_NRT"
    # Early-warning defaults: a detection within this distance of a field
    # raises a proximity alert, and only detections younger than this are
    # considered fresh.
    firms_alert_distance_km: float = 25.0
    firms_alert_max_age_hours: float = 48.0

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = value.upper()
        if upper not in allowed:
            raise ValueError(f"log_level must be one of {sorted(allowed)}")
        return upper

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> "Settings":
        """Refuse obviously unsafe configuration in production."""
        if not self.is_production:
            return self
        if not self.database_url:
            raise ValueError("AGROSAT_DATABASE_URL must be set when AGROSAT_ENV=production")
        url = make_url(self.database_url)
        username = url.username or ""
        password = url.password or ""
        weak_passwords = {"", _DEVELOPMENT_DEFAULT_PASSWORD, username}
        if password in weak_passwords:
            raise ValueError(
                "production database must not use the development default or "
                "empty/username-equal password; set POSTGRES_PASSWORD and build "
                "AGROSAT_DATABASE_URL from it"
            )
        if not self.auth_secret or self.auth_secret == _DEVELOPMENT_DEFAULT_AUTH_SECRET:
            raise ValueError(
                "AGROSAT_AUTH_SECRET must be set to a strong random value when "
                "AGROSAT_ENV=production"
            )
        if any(origin.strip() == "*" for origin in self.cors_origins):
            raise ValueError(
                "AGROSAT_CORS_ORIGINS must not contain the wildcard '*' when "
                "AGROSAT_ENV=production; list the exact origins instead"
            )
        return self

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def effective_auth_secret(self) -> str:
        """Signing key used for access tokens.

        Outside production an ephemeral development key is generated so local
        work never requires configuration; tokens then stop validating when the
        process restarts, which is the correct development behaviour.
        """
        if self.auth_secret and self.auth_secret != _DEVELOPMENT_DEFAULT_AUTH_SECRET:
            return self.auth_secret
        if self.is_production:  # pragma: no cover - guarded by the validator above
            raise RuntimeError("AGROSAT_AUTH_SECRET is required in production")
        return _ephemeral_dev_secret()


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance (call `get_settings.cache_clear()` in tests)."""
    return Settings()
