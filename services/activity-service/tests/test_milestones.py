"""The caller's milestones (ADR 0014): what their logs reached, and when."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import update

from app.models.activity import Activity
from app.models.user_activity import UserActivity
from app.services import milestones
from tests.conftest import make_regular_user
from tests.test_account_data import SECRET, _activity, _as
from tests.test_activity_endpoints import _get_app

ME, OTHER = uuid.UUID(make_regular_user().id), uuid.uuid4()
URL = "/activities/my/milestones"
START = dt.datetime(2026, 3, 2, 12, tzinfo=dt.UTC)  # a Monday
NOTHING = {"weeks": {"total": 0}, "personal": []}


@pytest_asyncio.fixture
async def bike(db_session) -> Activity:
    return await _activity(db_session)


@pytest.fixture
def add(db_session, bike):
    """``await add((accepted, done, impact), ...)``: ME's logs, accepted then; both may be left out."""
    async def _add(*logs: tuple, user: uuid.UUID = ME) -> None:
        for accepted, done, impact in ((*log, None, None)[:3] for log in logs):
            db_session.add(UserActivity(
                user_id=user, activity_id=bike.id, earned_points=1, created_at=accepted, done_at=done, impact=impact))
        await db_session.commit()

    return _add


@pytest_asyncio.fixture
async def get(client, session_factory):
    _as(client, make_regular_user(), session_factory)

    async def _get() -> dict:
        response = await client.get(URL)
        assert response.status_code == 200, response.text
        return response.json()

    yield _get
    _get_app(client).dependency_overrides.clear()


def dates(body: dict, kind: str, metric: str | None = None) -> dict[int, str]:
    return {m["threshold"]: m["reached_on"] for m in body["personal"] if (m["kind"], m["metric"]) == (kind, metric)}


def days(n: int) -> dt.timedelta:
    return dt.timedelta(days=n)


def test_thresholds_are_only_ever_added():
    """Nothing is stored, so changing or removing one takes a milestone from everyone who reached it.
    Adding one is fine: add it here too."""
    assert milestones.LOGS == (1, 10, 25, 50, 100, 250, 500, 1000)
    assert milestones.WEEKS == (2, 4, 12, 26, 52, 104)
    assert milestones.IMPACT == {
        "co2_kg": (10, 50, 100, 500, 1000), "trees": (1, 10, 50, 100),
        "water_l": (100, 1000, 10000), "waste_kg": (1, 10, 50, 100),
    }


@pytest.mark.asyncio
async def test_a_new_person_has_none_and_others_logs_never_count(get, add):
    assert await get() == NOTHING
    await add((START, None, {"trees": 5}), user=OTHER)
    assert await get() == NOTHING


@pytest.mark.asyncio
async def test_every_kind_newest_first(get, add):
    await add(*((START + days(n), None, {"trees": 1}) for n in range(10)))
    body = await get()
    assert body == {"weeks": {"total": 2}, "personal": [
        {"kind": "impact", "metric": "trees", "threshold": 10, "reached_on": "2026-03-11"},
        {"kind": "logs", "metric": None, "threshold": 10, "reached_on": "2026-03-11"},
        {"kind": "weeks", "metric": None, "threshold": 2, "reached_on": "2026-03-09"},
        {"kind": "impact", "metric": "trees", "threshold": 1, "reached_on": "2026-03-02"},
        {"kind": "logs", "metric": None, "threshold": 1, "reached_on": "2026-03-02"},
    ]}
    assert await get() == body


@pytest.mark.asyncio
async def test_decimals_add_up_to_exactly_the_threshold(get, add):
    await add(*((START + days(n), None, {"waste_kg": 0.1, "co2_kg": 3.333}) for n in range(9)))
    assert dates(await get(), "impact", "waste_kg") == {}
    await add((START + days(9), None, {"waste_kg": 0.1}))
    assert dates(await get(), "impact", "waste_kg") == {1: "2026-03-11"}  # as floats: 0.9999999999999999
    assert dates(await get(), "impact", "co2_kg") == {10: "2026-03-05"}  # 9.999 the day before


@pytest.mark.asyncio
async def test_one_log_can_reach_several(get, add):
    await add((START, None, {"water_l": 2500}))
    assert dates(await get(), "impact", "water_l") == {100: "2026-03-02", 1000: "2026-03-02"}


@pytest.mark.asyncio
@pytest.mark.parametrize("since_done", [None, days(3)])
async def test_weeks_turn_at_midnight_utc_before_monday(get, add, since_done):
    """By when it was done; by when it was accepted if the app didn't say."""
    def at(*moment: int) -> tuple:
        done = dt.datetime(*moment, tzinfo=dt.UTC)
        return (done, None) if since_done is None else (done + since_done, done)

    await add(at(2026, 12, 28, 0, 0), at(2027, 1, 3, 23, 59, 59))  # Monday and Sunday, over New Year
    assert (await get())["weeks"] == {"total": 1}
    await add(at(2027, 1, 4, 0, 0))
    body = await get()
    assert body["weeks"] == {"total": 2} and dates(body, "weeks") == {2: "2027-01-04"}


@pytest.mark.asyncio
async def test_other_time_zones_are_read_as_utc(get, add):
    berlin = dt.timezone(dt.timedelta(hours=1))
    await add((START,), (dt.datetime(2026, 3, 9, 0, 30, tzinfo=berlin),))  # still Sunday in UTC
    assert (await get())["weeks"] == {"total": 1}


@pytest.mark.asyncio
async def test_a_late_log_adds_but_moves_no_date(get, add):
    await add(*((START + days(7 * n), None, {"trees": 1}) for n in range(9)))
    before = await get()
    assert dates(before, "weeks") == {2: "2026-03-09", 4: "2026-03-23"}
    # Accepted last, done in a week of its own before all others
    await add((START + days(60), START - days(20), {"trees": 1}))
    after = await get()
    assert after["weeks"] == {"total": 10}
    assert [m for m in after["personal"] if m["threshold"] != 10] == before["personal"]
    # It reached the tenth of both, on the day it was done
    assert dates(after, "logs")[10] == dates(after, "impact", "trees")[10] == "2026-02-10"


@pytest.mark.asyncio
@pytest.mark.parametrize("swapped", [False, True])
async def test_logs_accepted_at_the_same_moment_count_in_id_order(get, db_session, bike, swapped):
    first, second = uuid.UUID(int=1), uuid.UUID(int=2)
    rows = [(first, START - days(1)), (second, START - days(2))]
    for log_id, done in reversed(rows) if swapped else rows:  # whichever was written first
        db_session.add(UserActivity(
            id=log_id, user_id=ME, activity_id=bike.id, earned_points=1, created_at=START, done_at=done, impact={"trees": 1}))
        await db_session.commit()
    body = await get()
    assert dates(body, "logs") == dates(body, "impact", "trees") == {1: "2026-03-01"}


@pytest.mark.asyncio
async def test_quiet_time_and_catalogue_changes_change_nothing(get, add, db_session, session_factory, client):
    await add(*((START + days(n), None, {"trees": 1}) for n in range(10)))  # months ago
    before = await get()
    await db_session.execute(update(Activity).values(is_active=False, impact={"trees": 0}, points=0))
    await db_session.commit()
    assert await get() == before


@pytest.mark.asyncio
async def test_empty_after_account_deletion(get, add, client):
    await add((START,))
    assert (await get())["personal"]
    deleted = await client.delete(f"/internal/users/{ME}", headers={"X-Internal-Secret": SECRET})
    assert deleted.status_code == 204
    assert await get() == NOTHING


@pytest.mark.asyncio
async def test_it_needs_a_login(client):
    assert (await client.get(URL)).status_code == 401
