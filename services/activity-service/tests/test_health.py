import os
from pathlib import Path

import pytest
from httpx import AsyncClient

os.environ.setdefault("CONFIG_FILE", str(Path(__file__).resolve().parents[1] / "config.yml"))

from app.main import app


@pytest.mark.asyncio
async def test_healthcheck():
    async with AsyncClient(app=app, base_url="http://test") as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
