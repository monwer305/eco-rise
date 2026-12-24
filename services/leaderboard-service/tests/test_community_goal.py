"""Community goal: one shared target, progress summed from the daily counters on read."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.security import get_token_payload
from app.models import ActivityDailyTotal, CommunityGoal, utcnow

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


async def _totals(session_factory, *rows: tuple[dt.date, dict]) -> None:
    async with session_factory() as session:
        for day, impact in rows:
            session.add(ActivityDailyTotal(day=day, activity_id=uuid.uuid4(), logs=1,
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

    for bad in ({"title": None}, {"ends_on": (TODAY - 5 * DAY).isoformat()}, {"target": 0}, {"x": 1}):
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
@pytest.mark.parametrize(("ended_days_ago", "shown"), [(1, True), (3, True), (4, False)])
async def test_an_ended_goal_shows_for_three_days(
    admin: TestClient, session_factory, ended_days_ago: int, shown: bool
) -> None:
    end = TODAY - ended_days_ago * DAY
    await _totals(session_factory, (end, {"co2_kg": 10}))
    assert admin.post(GOALS, json=_body(end - 5 * DAY, end)).status_code == 201
    goal = admin.get("/community/goal").json()["goal"]
    if shown:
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
