"""A request body over MAX_BODY_BYTES is a 413 (eco_common.body_limit)."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.config_utils import ConfigMapper


@pytest.mark.asyncio
async def test_a_body_over_the_limit_is_413(client: AsyncClient) -> None:
    limit = ConfigMapper.get().MAX_BODY_BYTES
    refused = await client.post("/activities/log", content=b" " * (limit + 1), headers={"X-Request-ID": "big-1"})
    assert refused.status_code == 413
    assert refused.json()["error"]["code"] == "body_too_large"
    assert refused.headers["X-Request-ID"] == "big-1"
    assert (await client.post("/activities/log", content=b" " * limit)).status_code != 413
