"""PERSONAL_DATA_TABLES matches the migrated schema, and deletion leaves nothing linked (ADR 0012)."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient

from eco_common.personal_data import PERSONAL_DATA_SERVICES
from eco_common.testing import personal_data_problems, rows_linked_to, schema_columns

from app.models.favourite_activity import FavouriteActivity
from app.personal_data import PERSONAL_DATA_TABLES
from tests.test_account_data import _activity, _as, _delete, _get_app, _submission


async def _linked(session_factory, person: uuid.UUID) -> dict[str, int]:
    async with session_factory() as session:
        conn = await session.connection()
        return await conn.run_sync(rows_linked_to, PERSONAL_DATA_TABLES, [str(person)])


@pytest.mark.asyncio
async def test_every_column_with_a_persons_id_is_declared(session_factory):
    async with session_factory() as session:
        conn = await session.connection()
        columns = await conn.run_sync(schema_columns)
    assert personal_data_problems(PERSONAL_DATA_TABLES, columns) == []


@pytest.mark.asyncio
async def test_deletion_leaves_no_declared_row_linked_to_the_person(client, db_session, session_factory):
    me = uuid.uuid4()
    bike = await _activity(db_session)
    await _submission(db_session, bike, me, pending_award=True)  # user_activities, award_outbox
    db_session.add(FavouriteActivity(user_id=me, activity_id=bike.id, position=0))
    await db_session.commit()
    seeded = await _linked(session_factory, me)
    assert all(seeded.values()), f"seed a row for every delete/anonymise column: {seeded}"

    try:
        _as(client, None, session_factory)
        assert (await _delete(client, me)).status_code == 204
    finally:
        _get_app(client).dependency_overrides.clear()

    left = await _linked(session_factory, me)
    assert not any(left.values()), left


@pytest.mark.asyncio
async def test_the_registry_routes_are_served_and_guarded(client: AsyncClient, session_factory):
    (activity,) = [s for s in PERSONAL_DATA_SERVICES if s.step == "activity"]
    try:
        _as(client, None, session_factory)
        assert (await client.get(activity.export_path)).status_code == 401
        assert activity.deletes
        assert (await _delete(client, uuid.uuid4(), secret=None)).status_code == 401
        assert (await _delete(client, uuid.uuid4(), secret="wrong")).status_code == 401
    finally:
        _get_app(client).dependency_overrides.clear()
