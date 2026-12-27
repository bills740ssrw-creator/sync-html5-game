"""Password hashing and access-token helpers.

Passwords are hashed with **Argon2id** (`argon2-cffi`), the reference
implementation for the algorithm recommended by current password-storage
guidance. Plaintext passwords never leave this module: the API layer receives
a hash string and nothing else.

Access tokens are signed **HS256 JWTs** (`PyJWT`). The signing key comes from
`AGROSAT_AUTH_SECRET` and is mandatory in production.

Nothing here talks to the database — services own persistence.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()


class TokenError(RuntimeError):
    """Raised when a token cannot be created or is not valid."""


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """A valid Argon2 hash of an unusable password.

    Verifying against this when a user does not exist keeps the response time
    of "unknown email" and "wrong password" comparable, so account existence
    cannot be probed by timing.
    """
    return _hasher.hash("agrosat-timing-equalisation-placeholder")


def hash_password(password: str) -> str:
    """Return the Argon2id hash of `password`."""
    if not password:
        raise ValueError("password must not be empty")
    return _hasher.hash(password)


def verify_password(password: str, encoded_hash: str) -> bool:
    """Return True when `password` matches `encoded_hash`."""
    if not password or not encoded_hash:
        return False
    try:
        _hasher.verify(encoded_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return True


def burn_password_comparison_time() -> None:
    """Spend the same work as a real verification for an unknown account."""
    verify_password("agrosat-timing-equalisation-placeholder", _dummy_hash())


def password_needs_rehash(encoded_hash: str) -> bool:
    """Return True when a stored hash should be upgraded to current parameters."""
    try:
        return _hasher.check_needs_rehash(encoded_hash)
    except InvalidHashError:
        return True


def create_access_token(
    *,
    user_id: uuid.UUID,
    email: str,
    secret: str,
    algorithm: str = "HS256",
    ttl_minutes: int = 60 * 24,
    now: datetime | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> tuple[str, datetime]:
    """Create a signed access token; returns the token and its expiry."""
    issued_at = now or datetime.now(UTC)
    expires_at = issued_at + timedelta(minutes=ttl_minutes)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "email": email,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "typ": "access",
    }
    if extra_claims:
        payload.update(extra_claims)
    token = jwt.encode(payload, secret, algorithm=algorithm)
    return token, expires_at


def decode_access_token(token: str, *, secret: str, algorithm: str = "HS256") -> dict[str, Any]:
    """Decode and validate an access token.

    Raises `TokenError` for any invalid, expired or malformed token — callers
    must not distinguish between those cases for the client.
    """
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[algorithm],
            options={"require": ["exp", "typ", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise TokenError(f"invalid token: {type(exc).__name__}") from exc
    if payload.get("typ") != "access":
        raise TokenError("unexpected token type")
    return payload


def user_id_from_token(payload: dict[str, Any]) -> uuid.UUID:
    """Extract the user id from a decoded token payload."""
    subject = payload.get("sub")
    if not isinstance(subject, str):
        raise TokenError("token is missing the subject claim")
    try:
        return uuid.UUID(subject)
    except ValueError as exc:
        raise TokenError("token subject is not a valid user id") from exc
