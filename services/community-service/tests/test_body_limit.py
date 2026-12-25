"""A request body over MAX_BODY_BYTES is a 413 (eco_common.body_limit). Needs no database."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config_utils import ConfigMapper
from app.main import create_app


@pytest.fixture(scope="module", autouse=True)
def setup_database() -> None:
    """Replaces conftest's: nothing here reaches the database."""


@pytest.fixture(autouse=True)
def clear_tables() -> None:
    """Replaces conftest's."""


def test_a_body_over_the_limit_is_413() -> None:
    client = TestClient(create_app())  # not entered: no consumer, no database
    limit = ConfigMapper.get().MAX_BODY_BYTES
    url = "/internal/leaderboard/update"
    refused = client.post(url, content=b" " * (limit + 1), headers={"X-Request-ID": "big-1"})
    assert refused.status_code == 413
    assert refused.json()["error"]["code"] == "body_too_large"
    assert refused.headers["X-Request-ID"] == "big-1"
    assert client.post(url, content=b" " * limit).status_code != 413
