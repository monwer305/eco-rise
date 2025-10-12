import os
from pathlib import Path

import pytest_asyncio
from httpx import AsyncClient

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yml"
os.environ.setdefault("CONFIG_FILE", str(CONFIG_PATH))

from app.main import create_app  # noqa: E402


@pytest_asyncio.fixture
async def client():
    app = create_app()
    async with AsyncClient(app=app, base_url="http://gateway.test") as async_client:
        yield async_client
