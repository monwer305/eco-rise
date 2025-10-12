import asyncio
import os
from pathlib import Path
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from eco_common.enums import UserRole
from eco_common.rate_limit import SlidingWindowRateLimiter
from fastapi.routing import APIRoute

TEST_CONFIG_PATH = Path(__file__).resolve().parent / "test_config.yml"
os.environ["CONFIG_FILE"] = str(TEST_CONFIG_PATH)
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_activity.db"

from app.config_utils import ConfigMapper, _settings_manager
from app.core.security import AuthenticatedUser
from app.main import create_app
from app.models.activity import Activity
from app.models.user_activity import UserActivity
from app.models.base import Base
from app.utils import rate_limit as rate_limit_module
from app.api.routes import submissions as submissions_module

_engine = None
_SessionLocal: async_sessionmaker | None = None


@pytest.fixture(autouse=True)
def force_test_config(monkeypatch):
    def _set(cls, config_path: str | None = None):
        return _settings_manager.set(str(TEST_CONFIG_PATH))

    def _get(cls):
        if _settings_manager._settings is None:
            _settings_manager.set(str(TEST_CONFIG_PATH))
        return _settings_manager.get()

    monkeypatch.setattr(ConfigMapper, "set", classmethod(_set))
    monkeypatch.setattr(ConfigMapper, "get", classmethod(_get))


@pytest.fixture(scope="session", autouse=True)
def setup_database() -> AsyncGenerator[None, None]:
    global _engine, _SessionLocal
    _settings_manager._default_config_path = str(TEST_CONFIG_PATH)
    ConfigMapper.set(str(TEST_CONFIG_PATH))
    settings = ConfigMapper.get()
    _engine = create_async_engine(settings.DATABASE_URL, future=True)
    _SessionLocal = async_sessionmaker(_engine, expire_on_commit=False)

    async def init() -> None:
        async with _engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    yield

    async def teardown() -> None:
        async with _engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await _engine.dispose()

    asyncio.run(teardown())
    db_path = Path("test_activity.db")
    if db_path.exists():
        db_path.unlink()


@pytest_asyncio.fixture(autouse=True)
async def clear_tables() -> None:
    assert _SessionLocal is not None
    async with _SessionLocal() as session:
        await session.execute(delete(UserActivity))
        await session.execute(delete(Activity))
        await session.commit()


@pytest.fixture(autouse=True)
def reset_rate_limiter(monkeypatch):
    limiter = SlidingWindowRateLimiter(limit=1000, window_seconds=0.1)
    monkeypatch.setattr(rate_limit_module, "submission_rate_limiter", limiter)
    monkeypatch.setattr(submissions_module, "submission_rate_limiter", limiter)


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    ConfigMapper.set(str(TEST_CONFIG_PATH))
    app = create_app()
    ConfigMapper.set(str(TEST_CONFIG_PATH))
    # Ensure admin submissions route takes precedence over dynamic activity lookup
    routes = list(app.router.routes)
    submissions_routes = [
        route for route in routes if isinstance(route, APIRoute) and route.path == "/activities/submissions"
    ]
    if submissions_routes:
        remaining = [route for route in routes if route not in submissions_routes]
        app.router.routes = submissions_routes + remaining
    async with AsyncClient(app=app, base_url="http://test") as async_client:
        yield async_client


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator:
    assert _SessionLocal is not None
    async with _SessionLocal() as session:
        yield session


@pytest.fixture(scope="session")
def session_factory():
    assert _SessionLocal is not None
    return _SessionLocal


def make_admin_user() -> AuthenticatedUser:
    return AuthenticatedUser(
        id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        email="admin@example.com",
        roles=[UserRole.SUPER_ADMIN],
    )


def make_regular_user() -> AuthenticatedUser:
    return AuthenticatedUser(
        id="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        email="user@example.com",
        roles=[UserRole.USER],
    )
