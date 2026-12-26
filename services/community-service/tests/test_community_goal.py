"""Community goal: one shared target, progress summed from the daily counters on read."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.security import get_token_payload
from app.models import ActivityDailyPerson, ActivityDailyTotal, CommunityGoal, utcnow

TODAY = utcnow().date()
DAY = dt.timedelta(days=1)
ADMIN = uuid.uuid4()
GOALS = "/admin/community/goals"


def _as(client: TestClient, *roles: str) -> None:
    client.app.dependency_overrides[get_token_payload] = lambda: {"sub": str(ADMIN), "roles": list(roles)}


@pytest.fixture
def admin(client: TestClient) -> TestClient:
    _as(client, "super_admin")
    yield client
    client.app.dependency_overrides.pop(get_token_payload, None)


def _body(start: dt.date = TODAY - DAY, end: dt.date = TODAY + DAY, **changes) -> dict:
    body = {"title": "Ten tonnes together", "metric": "co2_kg", "target": 100,
            "starts_on": start.isoformat(), "ends_on": end.isoformat()}
    return {**body, **changes}


async def _totals(session_factory, *rows: tuple[dt.date, dict], people: int = 3) -> None:
    async with session_factory() as session:
        for day, impact in rows:
            activity = uuid.uuid4()
            session.add_all(ActivityDailyPerson(day=day, activity_id=activity, user_id=uuid.UUID(int=n)) for n in range(people))
            session.add(ActivityDailyTotal(day=day, activity_id=activity, logs=people,
                                           **{m: impact.get(m, 0) for m in ("co2_kg", "water_l", "waste_kg", "trees")}))
        await session.commit()


def test_no_goal_is_null(client: TestClient) -> None:
    response = client.get("/community/goal")
    assert response.status_code == 200
    assert response.json() == {"goal": None}


@pytest.mark.asyncio
async def test_create_and_progress_counts_only_the_period_and_metric(admin: TestClient, session_factory) -> None:
    await _totals(
        session_factory,
        (TODAY - DAY, {"co2_kg": 30, "water_l": 500}),  # first day counts
        (TODAY, {"co2_kg": 12.5}),
        (TODAY + DAY, {"co2_kg": 7.5}),  # last day counts
        (TODAY - 2 * DAY, {"co2_kg": 1000}),  # before the goal
        (TODAY + 2 * DAY, {"co2_kg": 1000}),  # after it
    )
    response = admin.post(GOALS, json=_body(title="  Ten tonnes together  "))
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["title"] == "Ten tonnes together"
    assert created["progress"] == 50.0 and created["state"] == "in_progress"
    assert "created_by" not in created

    admin.app.dependency_overrides.pop(get_token_payload, None)
    public = admin.get("/community/goal").json()["goal"]
    assert public == created
    async with session_factory() as session:
        assert (await session.get(CommunityGoal, uuid.UUID(created["id"]))).created_by == ADMIN


@pytest.mark.asyncio
async def test_reached_may_exceed_target(admin: TestClient, session_factory) -> None:
    await _totals(session_factory, (TODAY, {"trees": 150}))
    goal = admin.post(GOALS, json=_body(metric="trees", target=100)).json()
    assert goal["state"] == "reached" and goal["progress"] == 150.0


@pytest.mark.parametrize(
    "changes",
    [
        {"target": 0},
        {"target": -5},
        {"target": "100"},
        {"target": 0.0004},  # would round to 0 in numeric(16,3)
        {"title": "Ten\u202etonnes"},
        {"title": "Ten\x07tonnes"},
        {"title": "Ten\u200btonnes"},  # zero-width space (Cf)
        {"title": "Ten\u200dtonnes"},  # zero-width joiner
        {"title": "\ufeffTen tonnes"},  # BOM
        {"starts_on": f"{TODAY.isoformat()}T00:00:00Z"},
        {"ends_on": f"{(TODAY + DAY).isoformat()}T00:00:00"},
        {"starts_on": TODAY.isoformat().replace("-", "")},
        {"starts_on": 1_766_534_400},
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 81},
        {"metric": "kilometres"},
        {"ends_on": (TODAY - 2 * DAY).isoformat()},  # before starts_on
        {"ends_on": (TODAY - DAY + 366 * DAY).isoformat()},  # 367 days
        {"created_by": str(uuid.uuid4())},
    ],
)
def test_invalid_goals_are_422(admin: TestClient, changes: dict) -> None:
    response = admin.post(GOALS, json=_body(**changes))
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"


def test_a_366_day_goal_is_fine(admin: TestClient) -> None:
    assert admin.post(GOALS, json=_body(TODAY, TODAY + 365 * DAY)).status_code == 201


def test_overlapping_goals_are_409(admin: TestClient) -> None:
    assert admin.post(GOALS, json=_body(TODAY, TODAY + 9 * DAY)).status_code == 201
    response = admin.post(GOALS, json=_body(TODAY + 9 * DAY, TODAY + 20 * DAY))  # shares one day
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "goal_overlap"
    later = admin.post(GOALS, json=_body(TODAY + 10 * DAY, TODAY + 20 * DAY))
    assert later.status_code == 201

    patched = admin.patch(f"{GOALS}/{later.json()['id']}", json={"starts_on": (TODAY + 5 * DAY).isoformat()})
    assert patched.status_code == 409
    assert patched.json()["error"]["code"] == "goal_overlap"


def test_patch_changes_only_what_is_sent(admin: TestClient) -> None:
    goal = admin.post(GOALS, json=_body()).json()
    response = admin.patch(f"{GOALS}/{goal['id']}", json={"target": 250.5, "title": "Bigger"})
    assert response.status_code == 200, response.text
    assert response.json() == {**goal, "target": 250.5, "title": "Bigger"}

    for bad in ({"title": None}, {"ends_on": (TODAY - 5 * DAY).isoformat()}, {"target": 0}, {"x": 1},
                {"ends_on": f"{(TODAY + 9 * DAY).isoformat()}T00:00:00Z"}):
        assert admin.patch(f"{GOALS}/{goal['id']}", json=bad).status_code == 422, bad
    assert admin.patch(f"{GOALS}/{uuid.uuid4()}", json={"target": 5}).status_code == 404


@pytest.mark.parametrize("roles", [["user"], ["org_admin"], []])
def test_only_super_admins_manage_goals(client: TestClient, roles: list[str]) -> None:
    _as(client, *roles)
    assert client.post(GOALS, json=_body()).status_code == 403
    assert client.patch(f"{GOALS}/{uuid.uuid4()}", json={"target": 5}).status_code == 403


def test_anonymous_gets_401(client: TestClient) -> None:
    assert client.post(GOALS, json=_body()).status_code == 401
    assert client.patch(f"{GOALS}/{uuid.uuid4()}", json={"target": 5}).status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize(("ended_days_ago", "shown"), [(0, False), (1, True), (3, True), (4, False)])
async def test_an_ended_goal_shows_for_three_days(
    admin: TestClient, session_factory, ended_days_ago: int, shown: bool
) -> None:
    end = TODAY - ended_days_ago * DAY
    await _totals(session_factory, (end, {"co2_kg": 10}))
    assert admin.post(GOALS, json=_body(end - 5 * DAY, end)).status_code == 201
    goal = admin.get("/community/goal").json()["goal"]
    if ended_days_ago == 0:
        assert goal["state"] == "in_progress"  # ends today: still on
    elif shown:
        assert goal["state"] == "ended" and goal["progress"] == 10.0
    else:
        assert goal is None


def test_active_goal_wins_over_a_recently_ended_one_and_future_goals_wait(admin: TestClient) -> None:
    admin.post(GOALS, json=_body(TODAY - 10 * DAY, TODAY - DAY, title="Old"))
    admin.post(GOALS, json=_body(TODAY + DAY, TODAY + 5 * DAY, title="Next"))
    assert admin.get("/community/goal").json()["goal"]["title"] == "Old"
    admin.post(GOALS, json=_body(TODAY, TODAY, title="Today"))
    assert admin.get("/community/goal").json()["goal"]["title"] == "Today"


@pytest.mark.asyncio
async def test_an_ended_goal_that_was_reached_stays_reached(admin: TestClient, session_factory) -> None:
    await _totals(session_factory, (TODAY - 2 * DAY, {"co2_kg": 100}))
    admin.post(GOALS, json=_body(TODAY - 3 * DAY, TODAY - 2 * DAY))
    assert admin.get("/community/goal").json()["goal"]["state"] == "reached"


def test_patch_within_its_own_range_and_invalid_periods(admin: TestClient) -> None:
    goal = admin.post(GOALS, json=_body(TODAY, TODAY + 9 * DAY)).json()
    url = f"{GOALS}/{goal['id']}"
    moved = admin.patch(url, json={"starts_on": (TODAY + DAY).isoformat(), "ends_on": (TODAY + 5 * DAY).isoformat()})
    assert moved.status_code == 200, moved.text  # overlapping its own old range is fine
    assert admin.patch(url, json={"ends_on": TODAY.isoformat()}).status_code == 422  # before starts_on
    assert admin.patch(url, json={"ends_on": (TODAY + 400 * DAY).isoformat()}).status_code == 422
    assert admin.patch(url, json={"target": 0.0004}).status_code == 422


def test_an_ended_goal_can_only_be_renamed(admin: TestClient) -> None:
    goal = admin.post(GOALS, json=_body(TODAY - 5 * DAY, TODAY - DAY)).json()
    url = f"{GOALS}/{goal['id']}"
    for change in ({"target": 5}, {"metric": "trees"}, {"ends_on": TODAY.isoformat()}):
        response = admin.patch(url, json=change)
        assert response.status_code == 409, change
        assert response.json()["error"]["code"] == "goal_ended"
    renamed = admin.patch(url, json={"title": "We did it", "target": goal["target"]})  # same value: no change
    assert renamed.status_code == 200 and renamed.json()["title"] == "We did it"


async def _concurrently(*requests: tuple[str, str, dict]) -> list[int]:
    from app.main import create_app  # pylint: disable=import-outside-toplevel

    app = create_app()
    app.dependency_overrides[get_token_payload] = lambda: {"sub": str(ADMIN), "roles": ["super_admin"]}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as http:
        responses = await asyncio.gather(*(http.request(m, u, json=b) for m, u, b in requests))
    return sorted(r.status_code for r in responses)


@pytest.mark.asyncio
async def test_concurrent_overlapping_creates_give_one_201_and_one_409() -> None:
    for _ in range(20):
        statuses = await _concurrently(
            ("POST", GOALS, _body(TODAY + 50 * DAY, TODAY + 60 * DAY)),
            ("POST", GOALS, _body(TODAY + 55 * DAY, TODAY + 65 * DAY)),
        )
        assert statuses[0] == 201 and statuses[1] == 409
        await _clear_goals()


@pytest.mark.asyncio
async def test_opposing_patches_never_500(admin: TestClient) -> None:
    """Each PATCH locks its row and then waits on the other's new range: a deadlock (40P01)."""
    for _ in range(100):  # the deadlock is a race: often enough to see it
        a = admin.post(GOALS, json=_body(TODAY + 10 * DAY, TODAY + 19 * DAY)).json()["id"]
        b = admin.post(GOALS, json=_body(TODAY + 30 * DAY, TODAY + 39 * DAY)).json()["id"]
        statuses = await _concurrently(
            ("PATCH", f"{GOALS}/{a}", {"ends_on": (TODAY + 35 * DAY).isoformat()}),
            ("PATCH", f"{GOALS}/{b}", {"starts_on": (TODAY + 15 * DAY).isoformat()}),
        )
        assert statuses == [409, 409] or statuses == [200, 409], statuses
        await _clear_goals()


async def _clear_goals() -> None:
    import app.db as app_db  # pylint: disable=import-outside-toplevel
    from sqlalchemy import delete  # pylint: disable=import-outside-toplevel

    async with app_db.get_session_factory()() as session:
        await session.execute(delete(CommunityGoal))
        await session.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize(("sqlstate", "raised"), [("40P01", "GoalOverlap"), ("23514", "InvalidGoal")])
async def test_deadlocks_and_check_violations_map_to_4xx_errors(sqlstate: str, raised: str) -> None:
    """The race above hits a deadlock only some of the time; this pins the mapping itself."""
    from sqlalchemy.exc import IntegrityError, OperationalError  # pylint: disable=import-outside-toplevel

    from app.services import goals  # pylint: disable=import-outside-toplevel

    class Orig(Exception):
        pass

    orig = Orig()
    orig.sqlstate = sqlstate
    error = (OperationalError if sqlstate == "40P01" else IntegrityError)("UPDATE", {}, orig)

    class Session:
        async def flush(self) -> None:
            raise error

        async def rollback(self) -> None:
            pass

    with pytest.raises(getattr(goals, raised)):
        await goals._flush(Session())  # pylint: disable=protected-access


@pytest.mark.asyncio
@pytest.mark.parametrize("people", [2, 3])
@pytest.mark.parametrize(
    ("amount", "ended", "state", "stand_in"),
    [(40, False, "in_progress", 0), (150, False, "reached", 100), (150, True, "reached", 100), (40, True, "ended", 0)],
)
async def test_progress_needs_three_contributors_but_the_state_stays_true(
    admin: TestClient, session_factory, people: int, amount: float, ended: bool, state: str, stand_in: float
) -> None:
    end = TODAY - DAY if ended else TODAY
    await _totals(session_factory, (end, {"co2_kg": amount}), people=people)
    # Neither others without the metric nor contributors outside the goal's days make up the number
    await _totals(session_factory, (end, {"water_l": 5}), (end - 9 * DAY, {"co2_kg": 7}), (end + DAY, {"co2_kg": 7}), people=9)
    created = admin.post(GOALS, json=_body(end - DAY, end)).json()
    goal = admin.get("/community/goal").json()["goal"]
    assert goal == created and goal["state"] == state
    assert (goal["progress_shown"], goal["progress"]) == ((True, amount) if people == 3 else (False, stand_in))
