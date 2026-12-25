"""Creating and reading circles (ADR 0013): POST /circles, GET /circles, GET /circles/{id}."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from app.circles.models import Circle, CircleMember
from app.circles.service import list_circles
from app.main import create_app
from tests.test_circles_membership import make_circle
from tests.test_user_data import _delete, _login, _rows

pytestmark = pytest.mark.usefixtures("circles_on")

ME, OTHER = uuid.uuid4(), uuid.uuid4()
BODY = {"name": "  Family \U0001f468\u200d\U0001f469\u200d\U0001f467 ", "time_zone": "Europe/Berlin", "consent_version": 1}


@pytest.fixture
def auth(client: TestClient, auth_names):
    """Logged in as ME, and an auth-service where everyone is called Zoe."""
    _login(client, ME)
    return auth_names


def _code(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def test_the_list_has_the_consent_version_to_start_one_with(client: TestClient, auth, monkeypatch) -> None:
    empty = {"items": [], "total": 0, "limit": 50, "offset": 0}
    assert client.get("/circles").json() == empty | {"consent_version": 1}
    monkeypatch.setattr("app.circles.service.CONSENT_VERSION", 2)
    version = client.get("/circles").json()["consent_version"]
    assert version == 2 and _code(client.post("/circles", json=BODY)) == (409, "consent_outdated")
    assert client.post("/circles", json=BODY | {"consent_version": version}).status_code == 201
    listed = client.get("/circles").json()
    assert (listed["total"], listed["consent_version"]) == (1, 2)


def test_create_list_and_read(client: TestClient, auth, session_factory, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    created = client.post("/circles", json=BODY, headers={"X-Request-ID": "req-1"})
    assert created.status_code == 201, created.text
    circle = created.json()
    (member,) = _rows(session_factory, CircleMember)
    assert circle == {
        "id": str(member.circle_id), "name": BODY["name"].strip(), "time_zone": "Europe/Berlin",
        "created_at": circle["created_at"], "member_count": 1, "my_role": "owner", "my_member_id": str(member.id),
        "show_pair_totals": False, "invite_expires_at": None,
    }
    assert (member.user_id, member.consent_version, member.show_pair_totals) == (ME, 1, False)
    sent = auth.calls.last.request
    assert (sent.headers["X-Internal-Secret"], sent.headers["X-Request-ID"]) == ("test-secret", "req-1")

    logged = " ".join(str(vars(record)) for record in caplog.records)
    assert not any(private in logged for private in ("Zoe", str(ME), "Family"))

    joined = asyncio.run(make_circle(session_factory, [(OTHER, 0), (ME, 1)]))  # joined before the other was made
    asyncio.run(make_circle(session_factory, [(OTHER, 0)]))
    page = client.get("/circles").json()
    assert (page["total"], page["items"][1]) == (2, circle)
    assert (page["items"][0]["id"], page["items"][0]["my_role"], page["items"][0]["member_count"]) == (
        str(joined), "member", 2,
    )
    second = client.get("/circles", params={"limit": 1, "offset": 1}).json()
    assert (second["total"], second["items"]) == (2, [circle])
    read = client.get(f"/circles/{joined}")
    assert read.json() == page["items"][0] | {"numbers": {
        "state": "pair_not_agreed", "first_shown_on": None, "updated_on": None, "this_week": None, "last_week": None},
        "challenge": None, "previous_challenge": None}
    assert not any(str(person) in created.text + read.text + json.dumps(page) for person in (ME, OTHER))


def test_a_circle_im_not_in_looks_like_no_circle(client: TestClient, auth, session_factory) -> None:
    theirs = asyncio.run(make_circle(session_factory, [(OTHER, 0)]))
    not_mine, unknown = client.get(f"/circles/{theirs}"), client.get(f"/circles/{uuid.uuid4()}")
    assert _code(not_mine) == (404, "not_found") and not_mine.content == unknown.content


@pytest.mark.parametrize(
    "change",
    [
        *({"name": n} for n in ("", "  \t", "a" * 41, "a\x00b", "a\nb", "a\u202eb", "a\u200bb", "\ud800", "a\u2028b", "a\u0378b", "a\uffffb", 7)),
        *({"name": n} for n in ("\u200d", "\u3164", "\u2800", "\u0301\ufe0f")),  # nothing to see
        *({"time_zone": z} for z in ("Mars/Olympus", "", "localtime", "../etc/passwd", None)),
        *({"consent_version": v} for v in ("1", True, 1.0, None)),
        {"counting_since": "2026-01-01T00:00:00Z"},
    ],
)
def test_invalid_circles(client: TestClient, auth, session_factory, change) -> None:
    response = client.post("/circles", content=json.dumps({**BODY, **change}))
    assert _code(response) == (422, "validation_error")
    assert not auth.called and _rows(session_factory, Circle) == []


def test_refusals_before_anything_is_written(client: TestClient, auth, session_factory) -> None:
    assert _code(client.post("/circles", json={**BODY, "consent_version": 2})) == (409, "consent_outdated")
    assert not auth.called
    for answer, expected in (
        (httpx.Response(200, json={"items": []}), (409, "display_name_required")),
        (httpx.ReadTimeout("slow"), (503, "names_unavailable")),
    ):
        auth.side_effect = [answer]
        assert _code(client.post("/circles", json=BODY)) == expected
    assert _rows(session_factory, Circle) == []


def test_a_deleted_person_cant_create(client: TestClient, auth, session_factory) -> None:
    assert _delete(client, ME).status_code == 204
    assert _code(client.post("/circles", json=BODY)) == (401, "unauthorized")
    _login(client, None)
    for method, path in (("POST", "/circles"), ("GET", "/circles"), ("GET", f"/circles/{uuid.uuid4()}")):
        assert client.request(method, path, json=BODY).status_code == 401
    assert _rows(session_factory, Circle) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("already_in", "created", "code"), [(0, 3, "too_many_owned_circles"), (8, 2, "too_many_circles")]
)
async def test_limits_hold_for_parallel_requests(client, auth, session_factory, already_in, created, code) -> None:
    for _ in range(already_in):
        await make_circle(session_factory, [(OTHER, 0), (ME, 1)])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app), base_url="http://test") as http:
        answers = await asyncio.gather(*(http.post("/circles", json=BODY) for _ in range(12)))
    assert sorted(a.status_code for a in answers) == [201] * created + [409] * (12 - created)
    assert {a.json()["error"]["code"] for a in answers if a.status_code == 409} == {code}
    async with session_factory() as session:
        assert (await list_circles(session, ME, limit=50, offset=0))[1] == already_in + created


def _start(client: TestClient, key: str, **change):
    return client.post("/circles", json=BODY | change, headers={"Idempotency-Key": key})


def test_starting_again_with_the_same_key(client: TestClient, auth, session_factory, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    first = _start(client, "key-one")
    assert first.status_code == 201 and "Idempotent-Replayed" not in first.headers
    assert client.post("/circles", json=BODY).status_code == client.post("/circles", json=BODY).status_code == 201
    # At the limit of three by now: the retry still gets its circle, a new key doesn't.
    again = _start(client, "key-one", name=BODY["name"].strip())
    assert (again.status_code, again.headers["Idempotent-Replayed"], again.json()) == (200, "true", first.json())
    assert _code(_start(client, "key-two")) == (409, "too_many_owned_circles")
    for change in ({"name": "Other"}, {"time_zone": "Europe/Paris"}):
        refused = _start(client, "key-one", **change)
        assert _code(refused) == (409, "idempotency_key_reused")
        assert "to start a circle" in refused.json()["error"]["message"]

    circle = f"/circles/{first.json()['id']}"
    assert client.patch(circle, json={"name": "Renamed"}).status_code == 200
    assert _code(_start(client, "key-one")) == (409, "idempotency_key_reused")
    assert len(_rows(session_factory, Circle)) == 3
    assert client.get("/leaderboard/me/export").json()["circles"][0]["idempotency_key"] == "key-one"
    assert "key-one" not in first.text + again.text + client.get("/circles").text + client.get(circle).text
    assert not any("key-one" in str(vars(record)) for record in caplog.records if record.name.startswith("app"))

    assert client.delete(circle).status_code == 204  # closed: the key is forgotten
    assert _start(client, "key-one").status_code == 201


def test_a_key_is_one_persons(client: TestClient, auth, session_factory) -> None:
    mine = _start(client, "same")
    _login(client, OTHER)
    theirs = _start(client, "same")
    assert (mine.status_code, theirs.status_code) == (201, 201) and mine.json()["id"] != theirs.json()["id"]
    _login(client, ME)
    assert _delete(client, ME).status_code == 204
    assert [m.user_id for m in _rows(session_factory, CircleMember)] == [OTHER]
    assert _code(_start(client, "same")) == (401, "unauthorized")


def test_an_unusable_key(client: TestClient, auth, session_factory) -> None:
    for key in ("", "has space", "x" * 256):
        assert _code(_start(client, key)) == (400, "invalid_idempotency_key")
    assert not auth.called and _rows(session_factory, Circle) == []


@pytest.mark.asyncio
async def test_parallel_requests_with_one_key_make_one_circle(client, auth, session_factory) -> None:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app), base_url="http://test") as http:
        sent = [http.post("/circles", json=BODY, headers={"Idempotency-Key": "k"}) for _ in range(8)]
        answers = await asyncio.gather(*sent)
    assert sorted(a.status_code for a in answers) == [200] * 7 + [201]
    assert len({a.json()["id"] for a in answers}) == 1
    async with session_factory() as session:
        assert (await list_circles(session, ME, limit=50, offset=0))[1] == 1


def test_off_every_route_is_unknown_but_export_and_deletion_work(
    client: TestClient, session_factory, monkeypatch
) -> None:
    assert "/circles" in client.get("/openapi.json").json()["paths"]
    monkeypatch.setenv("CIRCLES_ENABLED", "false")
    client = TestClient(create_app())
    _login(client, ME)
    spec = client.get("/openapi.json").json()
    assert not any(path.startswith(("/circles", "/blocks")) for path in spec["paths"])
    assert not {"CircleCreate", "CircleOut", "Page_CircleOut_"} & set(spec["components"]["schemas"])
    circle_id = asyncio.run(make_circle(session_factory, [(ME, 0)]))
    unknown = client.get("/no-such-route")
    for method, path in (("GET", "/circles"), ("POST", "/circles"), ("PUT", "/circles"), ("GET", "/circles/"),
                         ("GET", f"/circles/{circle_id}"), ("GET", "/circles/not-an-id")):
        response = client.request(method, path, content="{not json", follow_redirects=False)
        assert (response.status_code, response.content) == (404, unknown.content), (method, path)
    assert len(client.get("/leaderboard/me/export").json()["circles"]) == 1
    assert _delete(client, ME).status_code == 204
    assert _rows(session_factory, Circle) == []
