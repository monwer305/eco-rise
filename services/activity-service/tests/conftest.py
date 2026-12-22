import asyncio
import os
from pathlib import Path
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from eco_common.enums import UserRole
from eco_common.rate_limit import SlidingWindowRateLimiter
from eco_common.testing import get_test_database_url, truncate_all

TEST_CONFIG_PATH = Path(__file__).resolve().parent / "test_config.yml"
os.environ["CONFIG_FILE"] = str(TEST_CONFIG_PATH)
# Postgres database built by Flyway (see `make test`); tables are never created from models.
os.environ["DATABASE_URL"] = get_test_database_url()

from app.config_utils import ConfigMapper, _settings_manager
from app.core.security import AuthenticatedUser
from app.main import create_app
from app.db.base import Base  # registers every model, including unused ActivityLog
from app.utils import rate_limit as rate_limit_module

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
    yield
    asyncio.run(_engine.dispose())


@pytest_asyncio.fixture(autouse=True)
async def clear_tables() -> None:
    assert _engine is not None
    async with _engine.begin() as conn:
        await conn.run_sync(truncate_all, Base.metadata)


@pytest.fixture(autouse=True)
def outbox_uses_test_database(monkeypatch):
    """The award outbox opens its own sessions; point them at the test database."""
    from contextlib import asynccontextmanager

    from app.services import award_outbox

    @asynccontextmanager
    async def _session():
        assert _SessionLocal is not None
        async with _SessionLocal() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    monkeypatch.setattr(award_outbox, "_session", _session)


@pytest.fixture(autouse=True)
def reset_rate_limiter(monkeypatch):
    limiter = SlidingWindowRateLimiter(limit=1000, window_seconds=0.1)
    monkeypatch.setattr(rate_limit_module, "submission_rate_limiter", limiter)


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    ConfigMapper.set(str(TEST_CONFIG_PATH))
    app = create_app()
    ConfigMapper.set(str(TEST_CONFIG_PATH))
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
