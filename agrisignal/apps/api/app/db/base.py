"""Declarative base for all AgriSignal ORM models (SQLAlchemy 2.x style)."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class shared by every ORM model in the platform."""

    pass
