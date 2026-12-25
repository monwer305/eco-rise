"""Circles in account deletion and the data export (ADR 0013, ADR 0007)."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.circles.models import Circle, CircleMember
from app.services.user_data import delete_user_data
from tests.test_user_data import _delete, _login, _rows

JOINED = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
A, B, C, D = (uuid.uuid4() for _ in range(4))


async def make_circle(session_factory, people: list[tuple[uuid.UUID, int]], *, tie_ids: bool = False) -> uuid.UUID:
    """A circle with a live invite, owned by the first of ``people``: (user id, day they joined)."""
    circle = Circle(id=uuid.uuid4(), name="Family", time_zone="Europe/Berlin", invite_hash=uuid.uuid4().hex * 2,
                    invite_expires_at=JOINED)
    async with session_factory() as session:
        session.add(circle)
        await session.flush()
        for n, (user_id, day) in enumerate(people):
            session.add(CircleMember(
                id=uuid.UUID(int=(circle.id.int & ~0xFF) + n) if tie_ids else uuid.uuid4(),
                circle_id=circle.id, user_id=user_id, role="member" if n else "owner",
                joined_at=JOINED + dt.timedelta(days=day), consent_version=1, consented_at=JOINED,
                show_pair_totals=True,
            ))
        await session.commit()
    return circle.id


async def members(session_factory, circle_id: uuid.UUID) -> dict[uuid.UUID, str]:
    async with session_factory() as session:
        rows = await session.execute(
            select(CircleMember.user_id, CircleMember.role).where(CircleMember.circle_id == circle_id)
        )
        return {row.user_id: row.role for row in rows}


async def member_ref(session_factory, circle_id: uuid.UUID, user_id: uuid.UUID) -> str:
    async with session_factory() as session:
        return str(await session.scalar(
            select(CircleMember.id).where(CircleMember.circle_id == circle_id, CircleMember.user_id == user_id)
        ))


async def take_everyone_out(session_factory) -> None:
    """No memberships left, so an account deletion takes no circle's lock."""
    async with session_factory() as session:
        await session.execute(delete(CircleMember))
        await session.commit()


async def rows_of(session_factory, model) -> list:
    async with session_factory() as session:
        return list((await session.scalars(select(model))).all())


async def delete_person(session_factory, user_id: uuid.UUID) -> int:
    async with session_factory() as session:
        deleted = await delete_user_data(session, user_id)
        await session.commit()
        return deleted.circles


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("people", "leaver", "expected"),
    [
        ([(A, 5), (B, 3), (C, 1), (D, 2)], A, {B: "member", C: "owner", D: "member"}),  # longest-standing
        ([(A, 0), (B, 1), (C, 1)], A, {B: "owner", C: "member"}),  # a tie: the lower membership id
        ([(A, 0), (B, 1), (C, 2)], B, {A: "owner", C: "member"}),  # a plain member: no succession
        ([(A, 0)], A, None),  # nobody left: closed
    ],
)
async def test_deletion_passes_the_circle_on(session_factory, people, leaver, expected) -> None:
    circle_id = await make_circle(session_factory, people, tie_ids=True)
    assert await delete_person(session_factory, leaver) == 1
    assert await delete_person(session_factory, leaver) == 0  # repeating changes nothing
    assert await members(session_factory, circle_id) == (expected or {})
    async with session_factory() as session:
        circle = await session.get(Circle, circle_id)
        assert (circle is None) == (expected is None)
        if circle is not None:
            # Only a new owner ends the old owner's invite; any change ends the pair's agreement.
            kept_owner = expected.get(A) == "owner"
            assert (circle.invite_hash is not None, circle.invite_expires_at is not None) == (kept_owner, kept_owner)
        agreed = select(func.count()).select_from(CircleMember).where(CircleMember.show_pair_totals)
        assert await session.scalar(agreed) == 0


@pytest.mark.asyncio
async def test_deletion_covers_every_circle_and_no_other(session_factory) -> None:
    owned = await make_circle(session_factory, [(A, 0), (B, 1)])
    joined = await make_circle(session_factory, [(B, 0), (A, 1)])
    alone = await make_circle(session_factory, [(A, 0)])
    other = await make_circle(session_factory, [(C, 0), (B, 1)])
    assert await delete_person(session_factory, A) == 3
    assert [await members(session_factory, c) for c in (owned, joined, alone, other)] == [
        {B: "owner"}, {B: "owner"}, {}, {C: "owner", B: "member"},
    ]


@pytest.mark.asyncio
async def test_owner_and_successor_deleted_at_the_same_moment(session_factory) -> None:
    """Whoever gets the circle's lock second must see the role the first one just gave them."""
    for _ in range(15):
        a, b, c = (uuid.uuid4() for _ in range(3))
        # Each owns circles the other would inherit, so their locks also meet in both directions.
        shared = [await make_circle(session_factory, [(x, 0), (y, 1), (c, 2)]) for x, y in ((a, b), (b, a)) * 2]
        only_them = await make_circle(session_factory, [(a, 0), (b, 1)])
        await asyncio.wait_for(asyncio.gather(*(delete_person(session_factory, p) for p in (a, b))), timeout=20)
        assert [await members(session_factory, circle) for circle in shared] == [{c: "owner"}] * 4
        async with session_factory() as session:
            assert await session.get(Circle, only_them) is None


def test_export_lists_my_circles_and_nobody_else(client: TestClient, session_factory) -> None:
    asyncio.run(make_circle(session_factory, [(A, 0), (B, 1)]))
    asyncio.run(make_circle(session_factory, [(C, 0), (D, 1)]))
    _login(client, B)
    response = client.get("/leaderboard/me/export")
    joined = (JOINED + dt.timedelta(days=1)).isoformat().replace("+00:00", "Z")
    assert response.json()["circles"] == [
        {"name": "Family", "role": "member", "joined_at": joined, "consent_version": 1,
         "consented_at": JOINED.isoformat().replace("+00:00", "Z"), "show_pair_totals": True, "idempotency_key": None}
    ]
    assert str(A) not in response.text
    assert _delete(client, B).status_code == 204
    assert client.get("/leaderboard/me/export").json()["circles"] == []
    assert _rows(session_factory, CircleMember, user_id=B) == []
