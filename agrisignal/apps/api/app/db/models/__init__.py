"""ORM models.

Import every model module here so that `Base.metadata` is fully populated for
Alembic autogeneration and migrations.
"""

from app.db.models.crop import Crop

__all__ = ["Crop"]
