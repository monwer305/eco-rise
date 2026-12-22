"""SQLAlchemy declarative base."""

import datetime as dt

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def utcnow() -> dt.datetime:
    """Timezone-aware 'now' for timestamptz columns."""
    return dt.datetime.now(dt.UTC)
