"""Declarative base for all AgriSignal ORM models (SQLAlchemy 2.x style).

A deterministic constraint naming convention is applied so Alembic can
autogenerate migrations and downgrade them reliably (PostgreSQL cannot drop a
constraint without knowing its name).
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base class shared by every ORM model in the platform."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
