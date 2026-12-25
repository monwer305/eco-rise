import asyncio
import datetime as dt
import json
import os
import uuid
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
import respx
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from eco_common.testing import get_test_database_url, truncate_all

TEST_INTERNAL_SECRET = "test-secret"
ADMIN = uuid.uuid4()  # a super_admin, for circles_as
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


@pytest.fixture
def circles_on(monkeypatch):
    """CIRCLES_ENABLED for the ``client`` made after this: ``pytest.mark.usefixtures("circles_on")``."""
    monkeypatch.setenv("CIRCLES_ENABLED", "true")


@pytest.fixture
def circle_clock(monkeypatch):
    """The time circles count, show numbers and join at: 25 December 2026, 23:30 in Berlin; ``circle_clock(at)`` moves it."""
    from app.circles import challenges, counting, invites, numbers

    def set_to(at: dt.datetime) -> None:
        for module in (challenges, counting, invites, numbers):
            monkeypatch.setattr(module, "utcnow", lambda: at)

    set_to(dt.datetime(2026, 12, 25, 22, 30, tzinfo=dt.UTC))
    return set_to


@pytest.fixture
def auth_names(monkeypatch):
    """An auth-service that answers /internal/users/names: everyone is called Zoe."""
    from app.circles import names

    monkeypatch.setattr(ConfigMapper.get(), "AUTH_SERVICE_URL", "http://auth-service:8000/")

    def everyone(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"items": [{"id": i, "name": "Zoe"} for i in json.loads(request.content)["ids"]]})

    names.clear_cache()
    with respx.mock(assert_all_called=False) as router:
        yield router.post("http://auth-service:8000/internal/users/names").mock(side_effect=everyone)
    names.clear_cache()


@pytest_asyncio.fixture
async def circles_as(client, auth_names):
    """``await circles_as(user_id, method, path, json)`` calls as that person, so many
    people can call at the same moment."""
    from app.circles import limits
    from app.core.security import get_token_payload

    def caller(request: Request) -> dict:
        user = request.headers["X-Test-User"]
        return {"sub": user, "roles": ["super_admin" if user == str(ADMIN) else "user"], "type": "access"}

    client.app.dependency_overrides[get_token_payload] = caller
    limits.reset()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app), base_url="http://test") as http:

        async def call(user_id, method: str, path: str, json=None) -> httpx.Response:
            url = path if path.startswith(("/blocks", "/admin")) else f"/circles{path}"
            return await http.request(method, url, json=json, headers={"X-Test-User": str(user_id)})

        yield call
    limits.reset()
