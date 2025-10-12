import asyncio
import os
from pathlib import Path

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from sqlalchemy import delete

TEST_INTERNAL_SECRET = "test-secret"
TEST_CONFIG_PATH = Path(__file__).resolve().parent / "test_config.yml"
os.environ["CONFIG_FILE"] = str(TEST_CONFIG_PATH)
os.environ["INTERNAL_SECRET"] = TEST_INTERNAL_SECRET

from app.main import create_app
from app.config_utils import ConfigMapper
from app.db import dispose_engine, get_engine, get_session_factory
from app.models import Base, LeaderboardSnapshot, UserScore
from app.services.leaderboard import clear_leaderboard_cache


@pytest.fixture(scope="session", autouse=True)
def setup_database() -> None:
    ConfigMapper.set(str(TEST_CONFIG_PATH))
    engine = get_engine()

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    yield

    async def teardown() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await dispose_engine()

    asyncio.run(teardown())
    db_path = Path("test_leaderboard.db")
    if db_path.exists():
        db_path.unlink()


@pytest_asyncio.fixture(autouse=True)
async def clear_tables() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        await session.execute(delete(LeaderboardSnapshot))
        await session.execute(delete(UserScore))
        await session.commit()
    await clear_leaderboard_cache()


@pytest.fixture
def client() -> TestClient:
    ConfigMapper.set(str(TEST_CONFIG_PATH))
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
