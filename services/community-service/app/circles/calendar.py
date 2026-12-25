"""Days and weeks in a circle's own time zone (ADR 0013). Instants in and out are UTC."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

ONE_DAY = dt.timedelta(days=1)
# A log is given its day before it is committed, and our servers' clocks differ a little.
SETTLING = dt.timedelta(minutes=5)


def local_day(at: dt.datetime, time_zone: str) -> dt.date:
    """The date on the circle's calendar at this instant."""
    return at.astimezone(ZoneInfo(time_zone)).date()


def unsettled_day(at: dt.datetime, time_zone: str) -> dt.date:
    """The first day whose logs can still change, so aren't shown: today, and for SETTLING after
    midnight yesterday too."""
    return local_day(at - SETTLING, time_zone)


def start_of_day(day: dt.date, time_zone: str) -> dt.datetime:
    """The first instant of the day. Where clocks jump over midnight, the instant they jump (the
    day starts at 01:00); where midnight comes twice, the first one: both are what fold=0 means."""
    return dt.datetime.combine(day, dt.time(), ZoneInfo(time_zone)).astimezone(dt.UTC)


def next_midnight(at: dt.datetime, time_zone: str) -> dt.datetime:
    """When the circle's next day starts: always later than ``at``."""
    return start_of_day(local_day(at, time_zone) + ONE_DAY, time_zone)


def week_start(day: dt.date) -> dt.date:
    """The Monday of the day's week."""
    return day - dt.timedelta(days=day.weekday())
