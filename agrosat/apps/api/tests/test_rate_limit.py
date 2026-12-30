"""Auth endpoints must throttle repeated attempts per client (audit finding M3).

The limiter is a fixed window counted in memory; these tests pin both the
window arithmetic and the HTTP contract (`429` with the standard envelope).
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.rate_limit import RateLimiter, default_limiter, reset_default_limiter
from app.main import create_app


@pytest.fixture()
def auth_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """A client whose auth limits are two attempts per minute per scope."""
    monkeypatch.setenv("AGROSAT_AUTH_LOGIN_RATE_LIMIT_PER_MINUTE", "2")
    monkeypatch.setenv("AGROSAT_AUTH_REGISTER_RATE_LIMIT_PER_MINUTE", "2")
    get_settings.cache_clear()
    try:
        yield TestClient(create_app())
    finally:
        get_settings.cache_clear()
        reset_default_limiter()


LOGIN = {"email": "farmer@example.test", "password": "password123"}
REGISTER = {
    "email": "farmer@example.test",
    "password": "password123",
    "display_name": "Farmer",
}


def test_login_is_rate_limited_after_the_configured_limit(auth_client: TestClient) -> None:
    # The first attempts reach the (unreachable) database; only the third is
    # rejected by the limiter, which must answer with the error envelope.
    first = auth_client.post("/api/v1/auth/login", json=LOGIN)
    second = auth_client.post("/api/v1/auth/login", json=LOGIN)
    third = auth_client.post("/api/v1/auth/login", json=LOGIN)

    assert first.status_code != 429
    assert second.status_code != 429
    assert third.status_code == 429
    body = third.json()
    assert body["error"]["code"] == "rate_limited"
    assert "try again" in body["error"]["message"].lower()


def test_login_and_register_windows_are_independent(auth_client: TestClient) -> None:
    auth_client.post("/api/v1/auth/login", json=LOGIN)
    auth_client.post("/api/v1/auth/login", json=LOGIN)
    assert auth_client.post("/api/v1/auth/login", json=LOGIN).status_code == 429

    # Exhausting the login window must not throttle registration.
    first_register = auth_client.post("/api/v1/auth/register", json=REGISTER)
    second_register = auth_client.post("/api/v1/auth/register", json=REGISTER)
    third_register = auth_client.post("/api/v1/auth/register", json=REGISTER)

    assert first_register.status_code != 429
    assert second_register.status_code != 429
    assert third_register.status_code == 429


def test_limiter_counts_per_key_and_resets() -> None:
    limiter = RateLimiter()

    assert limiter.hit("login:1.2.3.4", limit=1) is True
    assert limiter.hit("login:1.2.3.4", limit=1) is False
    # A different client is unaffected.
    assert limiter.hit("login:5.6.7.8", limit=1) is True

    limiter.reset()
    assert limiter.hit("login:1.2.3.4", limit=1) is True


def test_limiter_window_expires() -> None:
    limiter = RateLimiter()

    assert limiter.hit("login:1.2.3.4", limit=1, now=100.0) is True
    assert limiter.hit("login:1.2.3.4", limit=1, now=101.0) is False
    # One minute later the window has rolled over.
    assert limiter.hit("login:1.2.3.4", limit=1, now=100.0 + 60.0) is True


def test_default_limiter_is_shared_and_resettable() -> None:
    assert default_limiter().hit("probe", limit=1) is True
    assert default_limiter().hit("probe", limit=1) is False
    reset_default_limiter()
    assert default_limiter().hit("probe", limit=1) is True


def test_rate_limit_uses_the_forwarded_client_address(auth_client: TestClient) -> None:
    """Behind a proxy every socket peer is the proxy; windows must key on the edge IP."""
    client_a = {"x-real-ip": "203.0.113.7"}
    client_b = {"x-real-ip": "203.0.113.8"}

    assert auth_client.post("/api/v1/auth/login", json=LOGIN, headers=client_a).status_code != 429
    assert auth_client.post("/api/v1/auth/login", json=LOGIN, headers=client_a).status_code != 429
    assert auth_client.post("/api/v1/auth/login", json=LOGIN, headers=client_a).status_code == 429
    # A different client behind the same proxy is not throttled by client A.
    assert auth_client.post("/api/v1/auth/login", json=LOGIN, headers=client_b).status_code != 429


def test_forwarded_for_is_used_when_real_ip_is_absent() -> None:
    from starlette.requests import Request

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/login",
            "headers": [(b"x-forwarded-for", b"198.51.100.4, 10.0.0.1")],
            "client": ("10.0.0.1", 1234),
        }
    )
    from app.api.deps import client_key

    assert client_key(request) == "198.51.100.4"
