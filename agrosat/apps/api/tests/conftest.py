"""Shared fixtures for API tests. These tests never require a live database."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.rate_limit import reset_default_limiter
from app.main import create_app


@pytest.fixture(autouse=True)
def _clean_rate_limiter() -> Iterator[None]:
    """Give every test its own rate-limit window (auth endpoints count attempts)."""
    reset_default_limiter()
    yield
    reset_default_limiter()


@pytest.fixture()
def client() -> TestClient:
    """A TestClient bound to a freshly configured app instance."""
    get_settings.cache_clear()
    try:
        return TestClient(create_app())
    finally:
        get_settings.cache_clear()
