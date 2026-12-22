import os
from pathlib import Path

import pytest_asyncio
from httpx import ASGITransport, AsyncClient

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yml"
os.environ.setdefault("CONFIG_FILE", str(CONFIG_PATH))

from app.main import create_app  # noqa: E402
from app.services.registry import close_clients  # noqa: E402

AUTH = "http://localhost:8000"
ACTIVITY = "http://localhost:8004"
LEADERBOARD = "http://localhost:8005"


@pytest_asyncio.fixture
async def app():
    application = create_app()
    yield application
    # Pooled downstream clients belong to this test's event loop.
    await close_clients()


@pytest_asyncio.fixture
async def client(app):
    transport = ASGITransport(app=app, client=("203.0.113.7", 50000))
    async with AsyncClient(transport=transport, base_url="http://gateway.test") as async_client:
        yield async_client
