"""PERSONAL_DATA_TABLES matches the migrated schema, and deletion leaves nothing linked (ADR 0012)."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from eco_common.db import _sync_pools
from eco_common.personal_data import PERSONAL_DATA_SERVICES
from eco_common.testing import personal_data_problems, rows_linked_to, schema_columns

from app.personal_data import PERSONAL_DATA_TABLES
from tests.test_account_deletion import _delete, _user


def _connection(test_settings):
    return _sync_pools[test_settings.database_uri].engine.connect()


def test_every_column_with_a_persons_id_is_declared(test_settings):
    with _connection(test_settings) as conn:
        assert personal_data_problems(PERSONAL_DATA_TABLES, schema_columns(conn)) == []


def test_deleting_an_account_leaves_no_declared_row_linked_to_it(client: TestClient, test_settings):
    user_id, email, auth, _ = _user(client)  # users, refresh_tokens
    agent = f"conformance-ua/{uuid.uuid4().hex}"
    # audit_events: id, email, IP ("testclient") and user agent
    wrong = {"email": email, "password": "Wrong-password!1"}
    assert client.post("/auth/login", json=wrong, headers={"user-agent": agent}).status_code == 401
    person = [user_id, email, agent, "testclient"]
    with _connection(test_settings) as conn:
        seeded = rows_linked_to(conn, PERSONAL_DATA_TABLES, person)
    assert all(seeded.values()), f"seed a row for every delete/anonymise column: {seeded}"

    assert _delete(client, auth).status_code == 202

    with _connection(test_settings) as conn:
        left = rows_linked_to(conn, PERSONAL_DATA_TABLES, person)
    assert not any(left.values()), left


def test_the_export_path_the_registry_lists_is_served_and_needs_a_login(client: TestClient):
    (auth,) = [s for s in PERSONAL_DATA_SERVICES if s.step == "auth"]
    assert not auth.deletes  # deletes in DELETE /users/me itself: no internal endpoint
    assert client.get(auth.export_path).status_code in (401, 403)
    assert client.get(auth.export_path, headers={"Authorization": "Bearer nope"}).status_code == 401
