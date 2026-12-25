"""Days and weeks in a circle's time zone (ADR 0013)."""

from __future__ import annotations

import datetime as dt

import pytest

from app.circles.calendar import local_day, next_midnight, start_of_day, week_start


def utc(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text).replace(tzinfo=dt.UTC)


@pytest.mark.parametrize(
    ("zone", "at", "day", "midnight"),
    [
        ("UTC", "2026-12-31T23:59:59.999999", "2026-12-31", "2027-01-01T00:00"),
        ("UTC", "2027-01-01T00:00", "2027-01-01", "2027-01-02T00:00"),  # midnight itself: the next one
        ("Pacific/Kiritimati", "2026-12-31T10:00", "2027-01-01", "2027-01-01T10:00"),  # UTC+14
        ("Pacific/Pago_Pago", "2027-01-01T10:59", "2026-12-31", "2027-01-01T11:00"),  # UTC-11
        ("Asia/Kathmandu", "2026-06-01T18:14", "2026-06-01", "2026-06-01T18:15"),  # UTC+5:45
        # Past years: governments change these rules (Cuba dropped its clock changes in 2026).
        # Clocks jump from 24:00 to 01:00: the day starts at 01:00, 23 hours long.
        ("America/Santiago", "2025-09-07T03:59", "2025-09-06", "2025-09-07T04:00"),
        ("America/Santiago", "2025-09-07T04:00", "2025-09-07", "2025-09-08T03:00"),
        ("Africa/Cairo", "2025-04-24T21:59", "2025-04-24", "2025-04-24T22:00"),
        # Clocks go back from 24:00 to 23:00: that hour comes twice, midnight once.
        ("America/Santiago", "2025-04-06T03:30", "2025-04-05", "2025-04-06T04:00"),
        ("Africa/Cairo", "2025-10-30T21:30", "2025-10-30", "2025-10-30T22:00"),
        # Clocks go back from 01:00 to 00:00: midnight comes twice, the day starts at the first.
        ("America/Havana", "2025-11-02T03:59", "2025-11-01", "2025-11-02T04:00"),
        ("America/Havana", "2025-11-02T05:30", "2025-11-02", "2025-11-03T05:00"),
    ],
)
def test_days(zone, at, day, midnight) -> None:
    assert local_day(utc(at), zone) == dt.date.fromisoformat(day)
    assert next_midnight(utc(at), zone) == utc(midnight)
    # The midnight is the new day's very first instant.
    assert local_day(utc(midnight), zone) == dt.date.fromisoformat(day) + dt.timedelta(days=1)
    assert local_day(utc(midnight) - dt.timedelta(microseconds=1), zone) == dt.date.fromisoformat(day)


def test_weeks_run_from_monday_across_the_year() -> None:
    monday = dt.date(2026, 12, 28)
    assert {week_start(monday + dt.timedelta(days=n)) for n in range(7)} == {monday}
    assert week_start(dt.date(2027, 1, 4)) == dt.date(2027, 1, 4)
    assert week_start(dt.date(2026, 12, 27)) == dt.date(2026, 12, 21)
    # A week with a clock change isn't 168 hours.
    assert start_of_day(dt.date(2025, 9, 8), "America/Santiago") - start_of_day(
        dt.date(2025, 9, 1), "America/Santiago") == dt.timedelta(hours=167)
