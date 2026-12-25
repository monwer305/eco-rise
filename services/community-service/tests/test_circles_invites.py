"""Invites: making, revoking and previewing a code, and how often one may try (ADR 0013)."""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import logging
import uuid

import httpx
import pytest
from redis.exceptions import ConnectionError as RedisDown
from sqlalchemy import update

from app.circles import invites, limits, names
from app.circles.membership import lock_circle
from app.circles.models import Circle
from app.config_utils import ConfigMapper
from tests.test_circles_membership import make_circle

pytestmark = pytest.mark.usefixtures("circles_on")

OWNER, MEMBER, ME = (uuid.uuid4() for _ in range(3))


def outcome(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


# Every route that takes a code, with what else its body needs.
CODE_ROUTES = [("/invites/preview", {}), ("/join", {"consent_version": 1})]


async def new_code(call, circle_id, owner=OWNER) -> str:
    response = await call(owner, "PUT", f"/{circle_id}/invite")
    assert response.status_code == 200, response.text
    return response.json()["code"]


async def _set(session_factory, circle_id, **values) -> None:
    async with session_factory() as session:
        await session.execute(update(Circle).where(Circle.id == circle_id).values(**values))
        await session.commit()


@pytest.mark.asyncio
async def test_invite_and_preview(circles_as, session_factory, auth_names, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    old = await new_code(circles_as, circle_id)
    made = await circles_as(OWNER, "PUT", f"/{circle_id}/invite")
    code, expires_at = made.json()["code"], made.json()["expires_at"]
    left = dt.datetime.fromisoformat(expires_at) - dt.datetime.now(dt.UTC)
    assert dt.timedelta(days=6, hours=23) < left <= dt.timedelta(days=7)
    assert len(code) == 16 and set(code) <= set(invites.ALPHABET) and made.headers["Cache-Control"] == "no-store"
    async with session_factory() as session:
        assert (await session.get(Circle, circle_id)).invite_hash == hashlib.sha256(code.encode()).hexdigest()
    seen = [(await circles_as(p, "GET", f"/{circle_id}")).json()["invite_expires_at"] for p in (OWNER, MEMBER)]
    assert seen == [expires_at, None]

    typed = f" {code[:4]}-{code[4:8]} {code[8:]}".lower().replace("0", "o").replace("1", "l")
    preview = {"name": "Family", "member_count": 2, "owner_name": "Zoe", "consent_version": 1, "already_member": False}
    assert (await circles_as(ME, "POST", "/invites/preview", {"code": typed})).json() == preview
    seen = await circles_as(MEMBER, "POST", "/invites/preview", {"code": code})
    assert seen.json() == {**preview, "already_member": True}

    names.clear_cache()
    auth_names.side_effect = [httpx.Response(200, json={"items": []}), httpx.ReadTimeout("slow")]
    assert (await circles_as(MEMBER, "POST", "/invites/preview", {"code": code})).json()["owner_name"] is None
    down = await circles_as(MEMBER, "POST", "/invites/preview", {"code": code})
    assert outcome(down) == (503, "names_unavailable")
    logged = " ".join(str(vars(record)) for record in caplog.records)
    assert not any(secret in logged for secret in (code, old, typed, "Zoe", str(ME)))


@pytest.mark.asyncio
async def test_every_code_that_doesnt_work_gets_the_same_answer(circles_as, session_factory) -> None:
    replaced_in, revoked_in, expired_in = [await make_circle(session_factory, [(OWNER, 0)]) for _ in range(3)]
    replaced, revoked, expired = [await new_code(circles_as, c) for c in (replaced_in, revoked_in, expired_in)]
    await new_code(circles_as, replaced_in)
    for _ in range(2):
        assert (await circles_as(OWNER, "DELETE", f"/{revoked_in}/invite")).status_code == 204
    a_minute_ago = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)  # "now" could be ahead again: WSL sets its clock back
    await _set(session_factory, expired_in, invite_expires_at=a_minute_ago)
    answers = []
    for code in (replaced, revoked, expired, "0" * 16, "", "U" * 16, "\x00", "\u0130" * 16, "9" * 64):
        person = uuid.uuid4()
        answers += [await circles_as(person, "POST", path, {"code": code, **more}) for path, more in CODE_ROUTES]
    assert {(a.status_code, a.content) for a in answers} == {(404, answers[0].content)}
    assert outcome(answers[0]) == (404, "invite_not_found")
    assert (await circles_as(OWNER, "GET", f"/{expired_in}")).json()["invite_expires_at"] is None
    for path, more in CODE_ROUTES:
        too_long = await circles_as(ME, "POST", path, {"code": "9" * 65, **more})
        assert outcome(too_long) == (422, "validation_error") and "999" not in too_long.text


@pytest.mark.asyncio
async def test_only_the_owner_manages_the_invite(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    for method in ("PUT", "DELETE"):
        async with session_factory() as session, asyncio.timeout(10):
            await lock_circle(session, circle_id)  # refused without waiting for the circle's lock
            assert outcome(await circles_as(MEMBER, method, f"/{circle_id}/invite")) == (403, "owner_only")
            outside = await circles_as(ME, method, f"/{circle_id}/invite")
        unknown = await circles_as(OWNER, method, f"/{uuid.uuid4()}/invite")
        assert outcome(outside) == (404, "not_found") and outside.content == unknown.content


@pytest.mark.asyncio
@pytest.mark.parametrize("redis", ["unset", "down", "full"])
async def test_ten_tries_a_minute_whatever_the_route(circles_as, monkeypatch, redis) -> None:
    keys = []

    class FakeRedis:
        async def eval(self, _script, _count, key, *_args) -> int:
            keys.append(key)
            if redis == "down":
                raise RedisDown(f"down {ME}")
            return -1

    if redis != "unset":
        monkeypatch.setattr(ConfigMapper.get(), "REDIS_URL", "redis://redis")
        monkeypatch.setattr(limits.Redis, "from_url", lambda *_a, **_k: FakeRedis())
    tries = (CODE_ROUTES * 12)[:12]
    answers = [await circles_as(ME, "POST", path, {"code": "x", **more}) for path, more in tries]
    allowed = 0 if redis == "full" else 10
    assert [a.status_code for a in answers] == [404] * allowed + [429] * (12 - allowed)
    assert outcome(answers[-1]) == (429, "rate_limited") and answers[-1].headers["Retry-After"] == "60"
    assert not any(str(ME) in key for key in keys) and len(keys) == (0 if redis == "unset" else 12)
    monkeypatch.setattr(limits, "MAX_PEOPLE", 3)
    for _ in range(5):
        await limits.codes._window.hit(str(uuid.uuid4()))
    assert len(limits.codes._window._requests) == 3
