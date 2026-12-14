"""Central application configuration.

All runtime configuration is loaded from environment variables (optionally from
a `.env` file during local development) via pydantic-settings. Secrets are
never hard-coded — see `.env.example` and docs/SECURITY.md.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    """Application settings, sourced from `AGRISIGNAL_*` environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="AGRISIGNAL_",
        env_file=".env",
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

    @property
    def is_production(self) -> bool:
        return self.env == "production"


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance (call `get_settings.cache_clear()` in tests)."""
    return Settings()
