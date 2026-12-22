"""Test helpers shared by the services' suites.

Tests run against a real Postgres database whose schema was created by the service's Flyway
migrations (``make test`` does this). They never build tables from the models, so a model
that disagrees with the migrations fails the drift test instead of hiding until production.

``alembic`` is used only as a library here, for its schema comparison. It is a dev
dependency of the services and imported lazily so production code never needs it.
"""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import MetaData, text
from sqlalchemy.engine import Connection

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
