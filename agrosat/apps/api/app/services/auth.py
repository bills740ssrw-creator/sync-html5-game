"""Authentication service.

* Passwords are stored as Argon2id hashes — plaintext is never persisted and
  never logged.
* Access tokens are signed JWTs; the signing key comes from the configuration
  and is mandatory in production.
* Login failures are deliberately indistinguishable ("invalid email or
  password") and cost roughly the same whether or not the account exists.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError, UnauthorizedError, ValidationError
from app.core.security import (
    TokenError,
    burn_password_comparison_time,
    create_access_token,
    decode_access_token,
    hash_password,
    user_id_from_token,
    verify_password,
)
from app.db.models.user import User
from app.db.repositories.users import UserRepository

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


def normalise_email(email: str) -> str:
    """Normalise an email address for storage and lookup."""
    return email.strip().lower()


def validate_email(email: str) -> str:
    """Validate and normalise an email address."""
    normalised = normalise_email(email)
    if not EMAIL_PATTERN.match(normalised):
        raise ValidationError("email must be a valid address")
    return normalised


def validate_password(password: str) -> str:
    """Validate a password against the minimum policy."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError(f"password must be at least {MIN_PASSWORD_LENGTH} characters long")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValidationError(f"password must be at most {MAX_PASSWORD_LENGTH} characters long")
    return password


class AuthService:
    """Registration, login and token issuing."""

    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._users = UserRepository(session)

    def register(
        self,
        *,
        email: str,
        password: str,
        display_name: str,
        preferred_language: str = "en",
    ) -> User:
        """Create a new account."""
        normalised_email = validate_email(email)
        validate_password(password)
        clean_name = display_name.strip()
        if not clean_name:
            raise ValidationError("display_name must not be empty")

        if self._users.get_by_email(normalised_email) is not None:
            raise ConflictError("an account with this email already exists")

        user = User(
            email=normalised_email,
            password_hash=hash_password(password),
            display_name=clean_name,
            preferred_language=preferred_language or "en",
        )
        self._users.add(user)
        self._session.commit()
        self._session.refresh(user)
        return user

    def authenticate(self, *, email: str, password: str) -> User:
        """Return the user for valid credentials, or raise `UnauthorizedError`."""
        user = self._users.get_by_email(normalise_email(email))
        if user is None:
            # Spend comparable time so account existence cannot be probed.
            burn_password_comparison_time()
            raise UnauthorizedError("invalid email or password")
        # Verify even for inactive accounts so that account state cannot be
        # probed by timing either.
        password_valid = verify_password(password, user.password_hash)
        if not user.is_active or not password_valid:
            raise UnauthorizedError("invalid email or password")

        user.last_login_at = datetime.now(UTC)
        self._session.commit()
        self._session.refresh(user)
        return user

    def issue_token(self, user: User) -> tuple[str, datetime]:
        """Return a signed access token and its expiry."""
        return create_access_token(
            user_id=user.id,
            email=user.email,
            secret=self._settings.effective_auth_secret,
            algorithm=self._settings.auth_algorithm,
            ttl_minutes=self._settings.auth_token_ttl_minutes,
        )

    def authenticate_token(self, token: str) -> User:
        """Return the user behind a bearer token, or raise `UnauthorizedError`."""
        try:
            payload = decode_access_token(
                token,
                secret=self._settings.effective_auth_secret,
                algorithm=self._settings.auth_algorithm,
            )
            user_id = user_id_from_token(payload)
        except TokenError as exc:
            raise UnauthorizedError("invalid or expired access token") from exc

        user = self._users.get(user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("invalid or expired access token")
        return user
