"""Shared "together" counters (Phase 1): people, logs and impact per activity and period."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from fastapi.testclient import TestClient

from app.config_utils import ConfigMapper
from app.core.security import get_optional_token_payload
from app.services.community import Period, clean_impact, InvalidImpact, period_start
from tests.test_leaderboard_endpoints import INTERNAL_SECRET

BIKE = uuid.uuid4()
TREES = uuid.uuid4()


def _event(
    client: TestClient,
    user: uuid.UUID,
    activity: uuid.UUID | None,
    *,
    points: int = 10,
    impact: dict | None = None,
    event_id: uuid.UUID | None = None,
    occurred_at: dt.datetime | None = None,
    expected_status: int = 201,
) -> dict:
    assert ConfigMapper.get().INTERNAL_SECRET == INTERNAL_SECRET
    body = {"event_id": str(event_id or uuid.uuid4()), "user_id": str(user), "points": points}
    if activity:
        body["activity_id"] = str(activity)
    if impact is not None:
        body["impact"] = impact
    if occurred_at:
        body["occurred_at"] = occurred_at.isoformat()
    response = client.post(
        "/internal/leaderboard/update", headers={"X-Internal-Secret": INTERNAL_SECRET}, json=body
    )
    assert response.status_code == expected_status, response.text
    return response.json()


def _two_more(client: TestClient, *activities: uuid.UUID) -> None:
    """Two more people log each activity, without impact: enough for its amounts to show (ADR 0016)."""
    for user in (uuid.uuid4(), uuid.uuid4()):
        for activity in activities:
            _event(client, user, activity)


def _as(client: TestClient, user: uuid.UUID | None) -> None:
    overrides = client.app.dependency_overrides
    if user is None:
        overrides.pop(get_optional_token_payload, None)
    else:
        overrides[get_optional_token_payload] = lambda: {"sub": str(user), "roles": ["user"]}


def test_people_logs_and_impact_add_up_together(client: TestClient) -> None:
    alice, bob = uuid.uuid4(), uuid.uuid4()
    _event(client, alice, BIKE, impact={"co2_kg": 2.1})
    _event(client, alice, BIKE, impact={"co2_kg": 1.05})  # same person twice: 1 person, 2 logs
    _event(client, bob, BIKE, impact={"co2_kg": 4.2})
    _event(client, bob, TREES, impact={"trees": 1})
    _two_more(client, BIKE, TREES)

    bike = client.get(f"/community/activities/{BIKE}").json()
    assert bike["people"] == 4 and bike["logs"] == 5
    assert bike["impact"] == {"co2_kg": 7.35}
    assert bike["period"] == "today" and bike["since"] == dt.datetime.now(dt.UTC).date().isoformat()
    assert bike["others"] is None  # anonymous caller

    everyone = client.get("/community/impact").json()
    assert everyone["people"] == 4 and everyone["logs"] == 8
    assert everyone["impact"] == {"co2_kg": 7.35, "trees": 1.0}


def test_others_leaves_the_caller_out(client: TestClient) -> None:
    me, someone = uuid.uuid4(), uuid.uuid4()
    _event(client, someone, BIKE)

    _as(client, me)
    try:
        # Right after logging, my own event may not have arrived yet: "others" is right either way.
        assert client.get(f"/community/activities/{BIKE}").json()["others"] == 1
        _event(client, me, BIKE)
        data = client.get(f"/community/activities/{BIKE}").json()
        assert data["people"] == 2 and data["others"] == 1
    finally:
        _as(client, None)


def test_others_logs_and_impact_are_the_same_before_and_after_my_events_arrive(client: TestClient) -> None:
    """The gateway adds the caller's own logs from activity-service; what it reads here must
    not depend on whether the caller's events have been consumed yet."""
    me, alice, bob = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    other_bike = uuid.uuid4()
    _event(client, alice, BIKE, impact={"co2_kg": 2.1})
    _event(client, alice, BIKE, impact={"co2_kg": 1.05})
    _event(client, bob, BIKE, impact={"co2_kg": 4.2})
    _event(client, me, other_bike, impact={"co2_kg": 9})  # another activity: never subtracted
    _two_more(client, other_bike)
    _event(client, me, BIKE, impact={"co2_kg": 5}, occurred_at=dt.datetime.now(dt.UTC) - dt.timedelta(days=2))

    _as(client, me)
    try:
        hidden = client.get(f"/community/activities/{BIKE}").json()
        assert (hidden["others"], hidden["others_logs"], hidden["others_impact"]) == (2, None, None)
        _event(client, uuid.uuid4(), BIKE)
        before = client.get(f"/community/activities/{BIKE}").json()
        assert (before["others"], before["others_logs"], before["others_impact"]) == (3, 4, {"co2_kg": 7.35})
        _event(client, me, BIKE, impact={"co2_kg": 1.0})
        _event(client, me, BIKE, impact={"co2_kg": 0.5})
        after = client.get(f"/community/activities/{BIKE}").json()
        assert (after["others"], after["others_logs"], after["others_impact"]) == (3, 4, {"co2_kg": 7.35})
        assert after["people"] == 4 and after["logs"] == 6
        # Over all time, my older log is left out too
        whole = client.get(f"/community/activities/{BIKE}", params={"period": "all"}).json()
        assert (whole["others_logs"], whole["others_impact"]) == (4, {"co2_kg": 7.35})
    finally:
        _as(client, None)
    anonymous = client.get(f"/community/activities/{BIKE}").json()
    assert anonymous["others_logs"] is None and anonymous["others_impact"] is None


def test_only_me_means_nobody_else(client: TestClient) -> None:
    me = uuid.uuid4()
    _event(client, me, BIKE, impact={"co2_kg": 1.0})
    _as(client, me)
    try:
        data = client.get(f"/community/activities/{BIKE}").json()
        assert (data["others"], data["others_logs"], data["others_impact"]) == (0, None, None)
    finally:
        _as(client, None)


def test_a_redelivered_event_never_counts_twice(client: TestClient) -> None:
    user, event_id = uuid.uuid4(), uuid.uuid4()
    _event(client, user, BIKE, impact={"co2_kg": 3}, event_id=event_id)
    _event(client, user, BIKE, impact={"co2_kg": 3}, event_id=event_id, expected_status=200)
    _two_more(client, BIKE)

    data = client.get(f"/community/activities/{BIKE}").json()
    assert data["logs"] == 3 and data["impact"] == {"co2_kg": 3.0}


def test_an_activity_worth_no_points_counts_but_scores_nothing(client: TestClient) -> None:
    user = uuid.uuid4()
    result = _event(client, user, TREES, points=0, impact={"trees": 1})

    assert result["new_total_points"] == 0 and result["applied"] is True
    assert client.get(f"/community/activities/{TREES}").json()["people"] == 1
    assert client.get("/leaderboard/global").json()["total"] == 0  # no 0-point rows on the board


def test_periods(client: TestClient) -> None:
    user = uuid.uuid4()
    now = dt.datetime.now(dt.UTC)
    _event(client, user, BIKE, impact={"co2_kg": 1})
    _event(client, user, BIKE, impact={"co2_kg": 10}, occurred_at=now - dt.timedelta(days=40))
    _two_more(client, BIKE)
    for _ in range(2):
        _event(client, uuid.uuid4(), BIKE, occurred_at=now - dt.timedelta(days=40))

    today = client.get("/community/impact", params={"period": "today"}).json()
    month = client.get("/community/impact", params={"period": "month"}).json()
    every = client.get("/community/impact", params={"period": "all"}).json()
    assert today["impact"] == {"co2_kg": 1.0} and month["impact"] == {"co2_kg": 1.0}
    assert every["impact"] == {"co2_kg": 11.0} and every["since"] is None and every["logs"] == 6
    assert client.get("/community/impact", params={"period": "year"}).status_code == 422


def test_period_starts() -> None:
    wednesday = dt.date(2026, 12, 23)
    assert period_start(Period.TODAY, wednesday) == wednesday
    assert period_start(Period.WEEK, wednesday) == dt.date(2026, 12, 21)  # Monday
    assert period_start(Period.MONTH, wednesday) == dt.date(2026, 12, 1)
    assert period_start(Period.ALL, wednesday) is None


def test_activities_page_most_people_first(client: TestClient) -> None:
    for _ in range(3):
        _event(client, uuid.uuid4(), BIKE)
    _event(client, uuid.uuid4(), TREES)
    _event(client, uuid.uuid4(), None)  # old-style event without an activity: scores only

    page = client.get("/community/activities").json()
    assert page["total"] == 2
    assert [(i["activity_id"], i["people"]) for i in page["items"]] == [(str(BIKE), 3), (str(TREES), 1)]

    second = client.get("/community/activities", params={"limit": 1, "offset": 1}).json()
    assert [i["activity_id"] for i in second["items"]] == [str(TREES)]


def test_bad_impact_is_rejected_and_unknown_metrics_ignored(client: TestClient) -> None:
    user = uuid.uuid4()
    response = client.post(
        "/internal/leaderboard/update",
        headers={"X-Internal-Secret": INTERNAL_SECRET},
        json={"event_id": str(uuid.uuid4()), "user_id": str(user), "points": 5, "impact": {"co2_kg": -1}},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"

    _event(client, user, BIKE, impact={"co2_kg": 1, "smiles": 3})
    _two_more(client, BIKE)
    assert client.get(f"/community/activities/{BIKE}").json()["impact"] == {"co2_kg": 1.0}


@pytest.mark.parametrize(
    "raw, expected",
    [
        (None, {}),
        ({}, {}),
        ({"co2_kg": 0}, {}),
        ({"co2_kg": 1.23456}, {"co2_kg": 1.235}),
        ({"trees": 10**9}, {"trees": 10_000.0}),  # capped
        ({"future_metric": 1}, {}),
    ],
)
def test_clean_impact(raw, expected) -> None:
    assert clean_impact(raw) == expected


@pytest.mark.parametrize("raw", [[1], "x", {"co2_kg": -1}, {"co2_kg": True}, {"co2_kg": float("nan")}])
def test_clean_impact_rejects(raw) -> None:
    with pytest.raises(InvalidImpact):
        clean_impact(raw)
