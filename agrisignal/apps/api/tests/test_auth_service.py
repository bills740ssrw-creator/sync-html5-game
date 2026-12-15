"""Unit tests for the authentication service using an in-memory repository."""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import cast

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ConflictError, UnauthorizedError
from app.core.security import create_access_token, hash_password
from app.db.models.user import User
from app.services.auth import AuthService


class FakeSession:
    """The subset of a SQLAlchemy session used by ``AuthService``."""

    def commit(self) -> None:
        """Pretend to commit the current transaction."""

    def refresh(self, _instance: object) -> None:
        """Pretend to refresh an ORM instance."""


class FakeUserRepository:
    """In-memory replacement for ``UserRepository``."""

    def __init__(self) -> None:
        self.users_by_email: dict[str, User] = {}
        self.users_by_id: dict[uuid.UUID, User] = {}

    def get(self, user_id: uuid.UUID) -> User | None:
        return self.users_by_id.get(user_id)

    def get_by_email(self, email: str) -> User | None:
        return self.users_by_email.get(email.lower())

    def add(self, user: User) -> User:
        if user.id is None:
            user.id = uuid.uuid4()
        self.users_by_email[user.email.lower()] = user
        self.users_by_id[user.id] = user
        return user


def _service(
    monkeypatch: pytest.MonkeyPatch,
    repository: FakeUserRepository,
    settings: Settings,
) -> AuthService:
    """Build an auth service whose repository is entirely in memory."""
    service = AuthService(cast(Session, FakeSession()), settings)
    monkeypatch.setattr(service, "_users", repository)
    return service


def _existing_user(*, email: str, password: str) -> User:
    user = User(
        id=uuid.uuid4(),
        email=email,
        password_hash=hash_password(password),
        display_name="Synthetic User",
        preferred_language="en",
        is_active=True,
    )
    return user


def test_registration_stores_argon2id_hash_not_plaintext(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Registration persists only an Argon2id password hash."""
    settings = Settings(env="test", auth_secret=secrets.token_hex(32))
    repository = FakeUserRepository()
    service = _service(monkeypatch, repository, settings)
    password = "correct horse battery staple"

    user = service.register(
        email="New.User@example.test",
        password=password,
        display_name="Synthetic User",
    )

    assert user.password_hash.startswith("$argon2id$")
    assert password not in user.password_hash
    assert repository.get_by_email("new.user@example.test") is user


def test_duplicate_email_raises_conflict_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A normalised duplicate email cannot create a second account."""
    settings = Settings(env="test", auth_secret=secrets.token_hex(32))
    repository = FakeUserRepository()
    existing = _existing_user(email="duplicate@example.test", password="valid password")
    repository.users_by_email[existing.email] = existing
    repository.users_by_id[existing.id] = existing
    service = _service(monkeypatch, repository, settings)

    with pytest.raises(ConflictError):
        service.register(
            email="DUPLICATE@example.test",
            password="another valid password",
            display_name="Synthetic User",
        )


def test_wrong_password_and_unknown_email_raise_same_unauthorized_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Login failures do not disclose whether an account exists."""
    settings = Settings(env="test", auth_secret=secrets.token_hex(32))
    repository = FakeUserRepository()
    existing = _existing_user(email="known@example.test", password="correct password")
    repository.users_by_email[existing.email] = existing
    repository.users_by_id[existing.id] = existing
    service = _service(monkeypatch, repository, settings)

    with pytest.raises(UnauthorizedError) as wrong_password:
        service.authenticate(email="known@example.test", password="wrong password")
    with pytest.raises(UnauthorizedError) as unknown_email:
        service.authenticate(email="unknown@example.test", password="wrong password")

    assert str(wrong_password.value) == str(unknown_email.value)
    assert str(wrong_password.value) == "invalid email or password"


def test_token_issue_and_verify_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    """A token issued by the service authenticates that same user."""
    settings = Settings(env="test", auth_secret=secrets.token_hex(32))
    repository = FakeUserRepository()
    user = _existing_user(email="roundtrip@example.test", password="correct password")
    repository.users_by_email[user.email] = user
    repository.users_by_id[user.id] = user
    service = _service(monkeypatch, repository, settings)

    token, expires_at = service.issue_token(user)
    authenticated = service.authenticate_token(token)

    assert authenticated is user
    assert expires_at.tzinfo is not None
    assert expires_at > datetime.now(UTC)


def test_expired_token_is_unauthorized(monkeypatch: pytest.MonkeyPatch) -> None:
    """Expired access tokens are rejected by the auth service."""
    settings = Settings(env="test", auth_secret=secrets.token_hex(32))
    repository = FakeUserRepository()
    user = _existing_user(email="expired@example.test", password="correct password")
    repository.users_by_email[user.email] = user
    repository.users_by_id[user.id] = user
    service = _service(monkeypatch, repository, settings)
    expired_token, _ = create_access_token(
        user_id=user.id,
        email=user.email,
        secret=settings.effective_auth_secret,
        ttl_minutes=1,
        now=datetime.now(UTC) - timedelta(hours=2),
    )

    with pytest.raises(UnauthorizedError):
        service.authenticate_token(expired_token)


def test_invalid_token_is_unauthorized(monkeypatch: pytest.MonkeyPatch) -> None:
    """Malformed access tokens are rejected by the auth service."""
    settings = Settings(env="test", auth_secret=secrets.token_hex(32))
    repository = FakeUserRepository()
    service = _service(monkeypatch, repository, settings)

    with pytest.raises(UnauthorizedError):
        service.authenticate_token("not-a-token")
