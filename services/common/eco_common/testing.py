"""Test helpers shared by the services' suites.

Tests run against a real Postgres database whose schema was created by the service's Flyway
migrations (``make test`` does this). They never build tables from the models, so a model
that disagrees with the migrations fails the drift test instead of hiding until production.

``alembic`` is used only as a library here, for its schema comparison. It is a dev
dependency of the services and imported lazily so production code never needs it.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from typing import Any

from sqlalchemy import MetaData, text
from sqlalchemy.engine import Connection

from eco_common.personal_data import ANONYMISE, DELETE, PersonalDataTables

TEST_DATABASE_URL_ENV = "TEST_DATABASE_URL"
FLYWAY_HISTORY_TABLE = "flyway_schema_history"


def get_test_database_url() -> str:
    """Return the Postgres URL for the test suite, or explain how to get one."""

    url = os.getenv(TEST_DATABASE_URL_ENV)
    if not url:
        raise RuntimeError(
            f"{TEST_DATABASE_URL_ENV} is not set. Run the tests with "
            "`make test SERVICE=<name>`, which creates a fresh database from the Flyway "
            "migrations and sets it for you."
        )
    if not url.startswith("postgresql"):
        raise RuntimeError(f"{TEST_DATABASE_URL_ENV} must point at Postgres, got {url!r}")
    return url


def truncate_all(connection: Connection, metadata: MetaData) -> None:
    """Empty every model table (keeps the schema and Flyway's history)."""

    tables = ", ".join(f'"{table.name}"' for table in metadata.sorted_tables)
    if tables:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


def schema_diff(connection: Connection, metadata: MetaData) -> list[Any]:
    """Differences between the live (Flyway-built) schema and the SQLAlchemy models.

    An empty list means the models and migrations agree. Server defaults are not compared:
    the migrations own them, and the models set values in Python.
    """

    from alembic.autogenerate import compare_metadata  # pylint: disable=import-outside-toplevel
    from alembic.migration import MigrationContext  # pylint: disable=import-outside-toplevel

    def include_object(obj, name, type_, reflected, compare_to):  # noqa: ARG001
        return not (type_ == "table" and name == FLYWAY_HISTORY_TABLE)

    context = MigrationContext.configure(
        connection,
        opts={
            "compare_type": True,
            "compare_server_default": False,
            "include_object": include_object,
        },
    )
    return compare_metadata(context, metadata)


# uuid columns with these names hold a person's id and must be declared (ADR 0012). Columns with
# other names that hold one (``users.id``, a JSONB list of entries) are declared by hand.
PERSON_ID_COLUMN = re.compile(r"user_id|[a-z0-9_]+_user_id|principal_id|created_by|updated_by")


def schema_columns(connection: Connection) -> dict[str, dict[str, str]]:
    """Table -> column -> data type of the live (Flyway-built) schema, Flyway's history left out."""

    rows = connection.execute(
        text(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name <> :history"
        ),
        {"history": FLYWAY_HISTORY_TABLE},
    )
    columns: dict[str, dict[str, str]] = {}
    for table, column, data_type in rows:
        columns.setdefault(table, {})[column] = data_type
    return columns


def personal_data_problems(declared: PersonalDataTables, columns: dict[str, dict[str, str]]) -> list[str]:
    """Why ``PERSONAL_DATA_TABLES`` doesn't describe the schema; empty when it does."""

    problems = [
        f"{table}.{column}: holds a person's id but isn't declared in PERSONAL_DATA_TABLES"
        for table, table_columns in sorted(columns.items())
        for column, data_type in sorted(table_columns.items())
        if data_type == "uuid" and PERSON_ID_COLUMN.fullmatch(column) and column not in declared.get(table, {})
    ]
    for table, table_columns in sorted(declared.items()):
        for column, action in sorted(table_columns.items()):
            if column not in columns.get(table, {}):
                problems.append(f"{table}.{column}: declared but not in the schema")
            if action not in (DELETE, ANONYMISE) and not re.fullmatch(r"keep: \S.*", action):
                problems.append(f"{table}.{column}: action must be delete, anonymise or 'keep: <reason>'")
    return problems


def rows_linked_to(connection: Connection, declared: PersonalDataTables, values: Sequence[str]) -> dict[str, int]:
    """For each ``delete``/``anonymise`` column, how many rows still contain one of ``values``.

    ``values`` are what identifies the person (their id, email, ...); compared case-insensitively
    as text, so JSONB and uuid columns are searched too.
    """

    params = {f"v{i}": value.lower() for i, value in enumerate(values)}
    counts: dict[str, int] = {}
    for table, table_columns in sorted(declared.items()):
        for column, action in sorted(table_columns.items()):
            if action in (DELETE, ANONYMISE):
                # Names come from the service's own declaration, never from input.
                found = " OR ".join(f'position(:{name} IN lower(CAST("{column}" AS text))) > 0' for name in params)
                query = f'SELECT count(*) FROM "{table}" WHERE {found}'
                counts[f"{table}.{column}"] = connection.execute(text(query), params).scalar_one()
    return counts
