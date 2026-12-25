"""PERSONAL_DATA_TABLES matches the migrated schema, and deletion leaves nothing linked (ADR 0012)."""

from __future__ import annotations

import asyncio
import uuid

from fastapi.testclient import TestClient

from eco_common.personal_data import PERSONAL_DATA_SERVICES
from eco_common.testing import personal_data_problems, rows_linked_to, schema_columns

from app.api.routes.admin import require_super_admin
from app.circles.models import CircleRemoval, CircleReport, UserBlock
from app.personal_data import PERSONAL_DATA_TABLES
from tests.test_circles_membership import make_circle
from tests.test_user_data import _delete, _login, _setup


def _run_sync(session_factory, fn, *args):
    async def run():
        async with session_factory() as session:
            conn = await session.connection()
            return await conn.run_sync(fn, *args)

    return asyncio.run(run())


def _add(session_factory, row) -> None:
    async def run():
        async with session_factory() as session:
            session.add(row)
            await session.commit()

    asyncio.run(run())


def test_every_column_with_a_persons_id_is_declared(session_factory) -> None:
    assert personal_data_problems(PERSONAL_DATA_TABLES, _run_sync(session_factory, schema_columns)) == []


def test_deletion_leaves_no_declared_row_linked_to_the_person(client: TestClient, session_factory) -> None:
    me, other = _setup(client)  # score, score events, counted days, a cheer
    circle_id = asyncio.run(make_circle(session_factory, [(me, 0), (other, 1)]))
    _add(session_factory, CircleRemoval(circle_id=circle_id, circle_name="x", user_id=me))
    _add(session_factory, UserBlock(blocker_user_id=me, blocked_user_id=other))
    _add(session_factory, UserBlock(blocker_user_id=other, blocked_user_id=me))
    for reporter, reported in ((me, other), (other, me)):
        _add(session_factory, CircleReport(circle_id=circle_id, circle_name="x", target_ref=uuid.uuid4(), reason="spam",
                                           reporter_user_id=reporter, reported_user_id=reported))
    client.app.dependency_overrides[require_super_admin] = lambda: {"sub": str(uuid.uuid4())}
    assert client.post("/admin/leaderboard/recalculate").status_code == 200  # snapshots
    client.app.dependency_overrides.pop(require_super_admin, None)
    seeded = _run_sync(session_factory, rows_linked_to, PERSONAL_DATA_TABLES, [str(me)])
    assert all(seeded.values()), f"seed a row for every delete/anonymise column: {seeded}"

    assert _delete(client, me).status_code == 204

    left = _run_sync(session_factory, rows_linked_to, PERSONAL_DATA_TABLES, [str(me)])
    assert not any(left.values()), left


def test_the_registry_routes_are_served_and_guarded(client: TestClient) -> None:
    (leaderboard,) = [s for s in PERSONAL_DATA_SERVICES if s.step == "leaderboard"]
    _login(client, None)
    assert client.get(leaderboard.export_path).status_code == 401
    assert leaderboard.deletes
    assert _delete(client, uuid.uuid4(), secret=None).status_code == 401
    assert _delete(client, uuid.uuid4(), secret="wrong").status_code == 401
