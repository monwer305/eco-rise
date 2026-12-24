import asyncio
import os
from pathlib import Path

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from eco_common.testing import get_test_database_url, truncate_all

TEST_INTERNAL_SECRET = "test-secret"
TEST_CONFIG_PATH = Path(__file__).resolve().parent / "test_config.yml"
os.environ["CONFIG_FILE"] = str(TEST_CONFIG_PATH)
os.environ["INTERNAL_SECRET"] = TEST_INTERNAL_SECRET
# Postgres database built by Flyway (see `make test`); tables are never created from models.
os.environ["DATABASE_URL"] = get_test_database_url()

import app.db as app_db  # noqa: E402
from app.config_utils import ConfigMapper  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from app.services.leaderboard import clear_leaderboard_cache  # noqa: E402
from app.services import recent  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def setup_database():
    """Point the app at the test database.

    NullPool: TestClient runs the app on its own event loop while async tests use
    pytest-asyncio's; pooled asyncio connections must not cross loops.
    """

    ConfigMapper.set(str(TEST_CONFIG_PATH))
    engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    app_db._engine = engine
    app_db._session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    yield
    asyncio.run(engine.dispose())
    app_db._engine = None
    app_db._session_factory = None


@pytest_asyncio.fixture(autouse=True)
async def clear_tables() -> None:
    async with app_db.get_engine().begin() as conn:
        await conn.run_sync(truncate_all, Base.metadata)
    await clear_leaderboard_cache()
    recent.clear_cache()


@pytest.fixture
def session_factory():
    return app_db.get_session_factory()


@pytest.fixture
def client() -> TestClient:
    ConfigMapper.set(str(TEST_CONFIG_PATH))
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def everyone_public(monkeypatch):
    """Treat everyone as public (named "<first 8 of id>"), for tests about rankings, not privacy."""
    from app.services import profiles

    async def public(user_ids):
        return {u: profiles.PublicProfile(display_name=str(u)[:8]) for u in user_ids}

    monkeypatch.setattr(profiles, "public_profiles", public)


@pytest.fixture(autouse=True)
def clear_profile_cache():
    from app.services import profiles

    profiles.clear_cache()
    yield
    profiles.clear_cache()
