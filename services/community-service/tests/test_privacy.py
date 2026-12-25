"""Privacy on leaderboards (Phase 1): only people who chose to be public are named."""

from __future__ import annotations

import functools
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config_utils import ConfigMapper
from app.services import profiles
from tests.test_leaderboard_endpoints import _post_score


@pytest.fixture
def auth_url(monkeypatch):
    monkeypatch.setattr(ConfigMapper.get(), "AUTH_SERVICE_URL", "http://auth-service:8000")


def _fake_auth(
    monkeypatch,
    public: dict[uuid.UUID, str | None],
    calls: list | None = None,
    fail: bool = False,
    avatars: dict[uuid.UUID, str] | None = None,
):
    async def fetch(_settings, user_ids):
        if calls is not None:
            calls.append(list(user_ids))
        if fail:
            raise httpx.ConnectError("down")
        return {
            u: profiles.PublicProfile(display_name=public[u], avatar_url=(avatars or {}).get(u))
            for u in user_ids
            if u in public
        }

    monkeypatch.setattr(profiles, "_fetch", fetch)


def _board(client: TestClient) -> list[dict]:
    return client.get("/leaderboard/global").json()["items"]


def test_without_auth_service_everyone_is_anonymous(client: TestClient) -> None:
    _post_score(client, uuid.uuid4(), 50)
    [entry] = _board(client)
    assert entry == {"rank": 1, "user_id": None, "anonymous": True, "display_name": None, "avatar_url": None,
                     "total_points": 50, "monthly_points": 50}


def test_public_people_are_named_and_anonymous_ones_are_not(client, auth_url, monkeypatch) -> None:
    mira, anon, nameless = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    _post_score(client, mira, 90)
    _post_score(client, anon, 60)
    _post_score(client, nameless, 30)
    mira_pic = "https://media.test/ecorise-avatars/avatars/mira/1.webp"
    _fake_auth(monkeypatch, {mira: "Mira", nameless: None}, avatars={mira: mira_pic})

    board = _board(client)
    assert [(e["rank"], e["user_id"], e["anonymous"], e["display_name"], e["avatar_url"]) for e in board] == [
        (1, str(mira), False, "Mira", mira_pic),
        (2, None, True, None, None),  # still counted and ranked, never named or pictured
        (3, str(nameless), False, None, None),  # public without a name or picture: the app shows a placeholder
    ]


def test_auth_failure_shows_everyone_anonymously_and_is_retried(client, auth_url, monkeypatch) -> None:
    mira = uuid.uuid4()
    _post_score(client, mira, 10)
    calls: list = []
    _fake_auth(monkeypatch, {mira: "Mira"}, calls, fail=True)
    assert _board(client)[0]["anonymous"] is True

    _fake_auth(monkeypatch, {mira: "Mira"}, calls)  # back up: not cached as anonymous
    assert _board(client)[0]["display_name"] == "Mira"
    assert len(calls) == 2


def test_answers_are_cached_briefly(client, auth_url, monkeypatch) -> None:
    mira = uuid.uuid4()
    _post_score(client, mira, 10)
    calls: list = []
    _fake_auth(monkeypatch, {mira: "Mira"}, calls)
    _board(client)
    _board(client)
    assert len(calls) == 1

    monkeypatch.setattr(ConfigMapper.get(), "PROFILE_CACHE_SECONDS", 0)
    profiles.clear_cache()
    _fake_auth(monkeypatch, {}, calls)  # Mira went anonymous
    _board(client)
    assert _board(client)[0]["anonymous"] is True
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_fetch_asks_auth_with_the_internal_secret(monkeypatch) -> None:
    mira, other = uuid.uuid4(), uuid.uuid4()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200, json={"items": [{"id": str(mira), "display_name": "Mira", "avatar_url": "https://media.test/m.webp"}]}
        )

    monkeypatch.setattr(httpx, "AsyncClient", functools.partial(httpx.AsyncClient, transport=httpx.MockTransport(handler)))
    settings = ConfigMapper.get()
    monkeypatch.setattr(settings, "AUTH_SERVICE_URL", "http://auth-service:8000/")
    monkeypatch.setattr(settings, "INTERNAL_SECRET", "s3cret")

    assert await profiles.public_profiles([mira, other, mira]) == {
        mira: profiles.PublicProfile(display_name="Mira", avatar_url="https://media.test/m.webp")
    }
    [request] = seen
    assert request.url.path == "/internal/users/profiles"
    assert request.url.params.get_list("ids") == [str(mira), str(other)]
    assert request.headers["X-Internal-Secret"] == "s3cret"


@pytest.mark.asyncio
async def test_an_older_auth_without_avatar_url_still_works(monkeypatch) -> None:
    mira = uuid.uuid4()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"items": [{"id": str(mira), "display_name": "Mira"}]})

    monkeypatch.setattr(httpx, "AsyncClient", functools.partial(httpx.AsyncClient, transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(ConfigMapper.get(), "AUTH_SERVICE_URL", "http://auth-service:8000")
    assert await profiles.public_profiles([mira]) == {mira: profiles.PublicProfile(display_name="Mira")}
