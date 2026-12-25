"""Cheers (Phase 1): one tap to encourage everyone who did an activity today."""

from __future__ import annotations

import datetime as dt
import uuid

from fastapi.testclient import TestClient

from app.core.security import get_optional_token_payload, get_token_payload
from tests.test_community import _event


def _login(client: TestClient, user: uuid.UUID | None) -> None:
    overrides = client.app.dependency_overrides
    if user is None:
        overrides.pop(get_token_payload, None)
        overrides.pop(get_optional_token_payload, None)
        return
    payload = {"sub": str(user), "roles": ["user"]}
    overrides[get_token_payload] = lambda: payload
    overrides[get_optional_token_payload] = lambda: payload


def _cheer(client: TestClient, activity: uuid.UUID, method: str = "POST"):
    return client.request(method, f"/community/activities/{activity}/cheers")


def test_cheering_everyone_who_did_it_today(client: TestClient) -> None:
    bike = uuid.uuid4()
    alice, bob, carol = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    _event(client, alice, bike)
    _event(client, bob, bike)

    _login(client, carol)  # someone who didn't bike can cheer those who did
    cheered = _cheer(client, bike)
    assert cheered.status_code == 200, cheered.text
    body = cheered.json()
    assert (body["period"], body["people"], body["others"], body["cheers"], body["cheered"]) == (
        "today", 2, 2, 1, True,
    )

    _login(client, alice)
    assert _cheer(client, bike).json()["cheers"] == 2

    _login(client, None)  # public counters show cheers, never who
    public = client.get(f"/community/activities/{bike}").json()
    assert public["cheers"] == 2 and public["cheered"] is None


def test_cheering_twice_the_same_day_counts_once(client: TestClient) -> None:
    bike, user = uuid.uuid4(), uuid.uuid4()
    _event(client, uuid.uuid4(), bike)
    _login(client, user)
    assert _cheer(client, bike).json()["cheers"] == 1
    assert _cheer(client, bike).json()["cheers"] == 1


def test_a_cheer_can_be_taken_back(client: TestClient) -> None:
    bike, user = uuid.uuid4(), uuid.uuid4()
    _event(client, uuid.uuid4(), bike)
    _login(client, user)
    _cheer(client, bike)
    undone = _cheer(client, bike, "DELETE")
    assert undone.status_code == 200
    assert (undone.json()["cheers"], undone.json()["cheered"]) == (0, False)
    assert _cheer(client, bike, "DELETE").json()["cheers"] == 0  # again: no-op


def test_nothing_to_cheer_when_nobody_did_it_today(client: TestClient) -> None:
    _login(client, uuid.uuid4())
    response = _cheer(client, uuid.uuid4())
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "nothing_to_cheer"


def test_cheering_needs_a_login(client: TestClient) -> None:
    bike = uuid.uuid4()
    _event(client, uuid.uuid4(), bike)
    _login(client, None)
    assert _cheer(client, bike).status_code == 401
    assert _cheer(client, bike, "DELETE").status_code == 401


def test_cheers_appear_in_every_together_view(client: TestClient) -> None:
    bike, trees = uuid.uuid4(), uuid.uuid4()
    _event(client, uuid.uuid4(), bike)
    _event(client, uuid.uuid4(), trees)
    for user in (uuid.uuid4(), uuid.uuid4()):
        _login(client, user)
        _cheer(client, bike)
    _cheer(client, trees)
    _login(client, None)

    assert client.get("/community/impact").json()["cheers"] == 3
    items = {i["activity_id"]: i["cheers"] for i in client.get("/community/activities").json()["items"]}
    assert items == {str(bike): 2, str(trees): 1}
    # Cheers are per day; "all" counts every day's
    assert client.get(f"/community/activities/{bike}", params={"period": "all"}).json()["cheers"] == 2


def test_the_activities_page_says_others_and_cheered_when_signed_in(client: TestClient) -> None:
    """Known issue #41: the list used to ignore the token (others/cheered always null)."""
    bike, trees, walk = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    me, bob, carol = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    _event(client, me, bike)
    _event(client, me, bike)
    _event(client, bob, bike)
    _event(client, carol, trees)
    _event(client, bob, walk)
    _event(client, carol, walk)
    _event(client, me, walk, occurred_at=dt.datetime.now(dt.UTC) - dt.timedelta(days=2))  # not today

    _login(client, me)
    assert _cheer(client, trees).status_code == 200
    page = client.get("/community/activities").json()
    seen = {i["activity_id"]: (i["people"], i["others"], i["cheered"]) for i in page["items"]}
    assert seen == {
        str(bike): (2, 1, False),  # I did it: left out of others
        str(trees): (1, 1, True),  # I cheered it today
        str(walk): (2, 2, False),  # I did it, but not today
    }
    # Over the month my walk two days ago counts (when it's still this month)
    if (dt.datetime.now(dt.UTC) - dt.timedelta(days=2)).month == dt.datetime.now(dt.UTC).month:
        month = client.get("/community/activities", params={"period": "month"}).json()
        assert {i["activity_id"]: i["others"] for i in month["items"]}[str(walk)] == 2
        assert {i["activity_id"]: i["people"] for i in month["items"]}[str(walk)] == 3

    _login(client, None)
    anonymous = client.get("/community/activities").json()
    assert all(i["others"] is None and i["cheered"] is None for i in anonymous["items"])
