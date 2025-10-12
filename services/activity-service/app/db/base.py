"""Import models for Alembic's autogenerate."""

from app.models.activity import Activity  # noqa: F401
from app.models.activity_log import ActivityLog  # noqa: F401
from app.models.user_activity import UserActivity  # noqa: F401
from app.models.base import Base

__all__ = ["Base", "Activity", "ActivityLog", "UserActivity"]
