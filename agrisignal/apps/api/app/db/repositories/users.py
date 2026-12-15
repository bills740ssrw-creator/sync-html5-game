"""User persistence."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.user import User


class UserRepository:
    """Read/write access to the `users` table."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, user_id: uuid.UUID) -> User | None:
        """Return the user with `user_id`, or None."""
        return self._session.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        """Return the user with `email` (case-insensitive), or None."""
        statement = select(User).where(func.lower(User.email) == email.lower())
        return self._session.execute(statement).scalar_one_or_none()

    def add(self, user: User) -> User:
        """Stage a new user for insertion."""
        self._session.add(user)
        return user

    def count(self) -> int:
        """Return the number of registered users."""
        statement = select(func.count()).select_from(User)
        return int(self._session.execute(statement).scalar_one())
