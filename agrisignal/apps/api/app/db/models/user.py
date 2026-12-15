"""User accounts.

Passwords are stored only as hashes produced by the password-hashing helper in
`app.core.security` (Argon2id). The plaintext password never reaches this
layer, a log line or a response.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.mixins import TimestampMixin


class User(Base, TimestampMixin):
    """A registered AgriSignal user."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Normalised to lower case by the service layer; uniqueness is enforced by
    # the database as well.
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    # Argon2id encoded hash — never a plaintext password.
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(120))
    preferred_language: Mapped[str] = mapped_column(String(16), default="en")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<User email={self.email!r}>"
