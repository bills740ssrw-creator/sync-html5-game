"""Shared fixtures for API tests. These tests never require a live database."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app


@pytest.fixture()
def client() -> TestClient:
    """A TestClient bound to a freshly configured app instance."""
    get_settings.cache_clear()
    try:
        return TestClient(create_app())
    finally:
        get_settings.cache_clear()
