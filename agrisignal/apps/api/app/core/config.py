"""Central application configuration.

All runtime configuration is loaded from environment variables (optionally from
a `.env` file during local development) via pydantic-settings. Secrets are
never hard-coded — see `.env.example` and docs/SECURITY.md.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

Environment = Literal["development", "test", "production"]

# Local default from .env.example / docker-compose.yml — must never reach a
# production database.
_DEVELOPMENT_DEFAULT_PASSWORD = "agrisignal"


def _find_dotenv() -> str:
    """Locate the repository-root `.env` regardless of the process CWD.

    The documented quickstart runs `uvicorn` and `alembic` from `apps/api`, so
    a CWD-relative ".env" would silently miss the repository root file. We walk
    up from this source file to the directory containing `pyproject.toml`.
    For installs whose source is not the repository (e.g. a Docker image where
    the package lives in site-packages), no marker is found and the previous
    CWD-relative behaviour is kept — the container reads /opt/agrisignal/.env.
    """
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return str(parent / ".env")
    return ".env"


class Settings(BaseSettings):
    """Application settings, sourced from `AGRISIGNAL_*` environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="AGRISIGNAL_",
        env_file=_find_dotenv(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Application ---------------------------------------------------------
    app_name: str = "AgriSignal API"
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
        """Refuse obviously unsafe database configuration in production."""
        if not self.is_production:
            return self
        if not self.database_url:
            raise ValueError(
                "AGRISIGNAL_DATABASE_URL must be set when AGRISIGNAL_ENV=production"
            )
        url = make_url(self.database_url)
        username = url.username or ""
        password = url.password or ""
        weak_passwords = {"", _DEVELOPMENT_DEFAULT_PASSWORD, username}
        if password in weak_passwords:
            raise ValueError(
                "production database must not use the development default or "
                "empty/username-equal password; set POSTGRES_PASSWORD and build "
                "AGRISIGNAL_DATABASE_URL from it"
            )
        return self

    @property
    def is_production(self) -> bool:
        return self.env == "production"


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance (call `get_settings.cache_clear()` in tests)."""
    return Settings()
