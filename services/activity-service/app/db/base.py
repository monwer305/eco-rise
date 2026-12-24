"""Import every model so Base.metadata is complete (used by the schema drift test)."""

from app.models.activity import Activity  # noqa: F401
from app.models.activity_log import ActivityLog  # noqa: F401
from app.models.award_outbox import AwardOutbox  # noqa: F401
from app.models.deleted_user import DeletedUser  # noqa: F401
from app.models.favourite_activity import FavouriteActivity  # noqa: F401
from app.models.user_activity import UserActivity  # noqa: F401
from app.models.base import Base

__all__ = ["Base", "Activity", "ActivityLog", "AwardOutbox", "FavouriteActivity", "UserActivity"]
