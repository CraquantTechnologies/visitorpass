"""Import every model module here so Alembic can see its tables."""

from app.models.base import Base

__all__ = ["Base"]
