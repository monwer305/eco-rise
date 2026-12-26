import os
import sys
import types
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

COMMON_DIR = ROOT_DIR.parent / "common"
if str(COMMON_DIR) not in sys.path:
    sys.path.insert(0, str(COMMON_DIR))

pytest.importorskip("httpx", reason="httpx is required by FastAPI's TestClient")

if "yaml" not in sys.modules:
    yaml_stub = types.ModuleType("yaml")

    def _safe_load(stream):
        import json

        return json.load(stream)

    yaml_stub.safe_load = _safe_load
    sys.modules["yaml"] = yaml_stub

from eco_common.db import _sync_pools, get_sync_session
from eco_common.testing import get_test_database_url, truncate_all

from app.config_utils import ConfigMapper, Settings
from app.models import Base

TEST_PRIVATE_KEY = """-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQCDza3HoyodTFSN\nVNL6O5xTzZ6CuDjOmYMohrWfMLT2ddj0PmwiU1MMeeC8+E/ZCQ60SanQoV+/joxk\ncDCFewtyzcjgGKIbkNJYhgCeSSPAXjqB2KCpKl0Nho+qxdzlp8zoO1uBzAFrPd23\nVFVxxIE3XgeAvRfXsgCLpVbIH5LZ6mUYE6efC2gSp9dwoj2rQwEfNF7xZAHBW1L1\neeiDhHQYePTPamsNIITJiJ2eYqc7wf5SuySTfDJcJ4NpP/y5++fHC2R7shyJWsLn\nxC0P0terNln1Y2aeEF9bideIvpGlrFgnAyLsxAVUt3d2We5xvhIzyKJfdxaNfBct\ngmf+UUnBAgMBAAECgf9o4QxHWi6eNv7mTM5qZW91FUlB+2rjUIRthcPqyHc3Js9c\niyTAq6KKFZwfbU0cXCNh6BFDUns+PSVknAwAKx5mXBmxOJNwxpdFRFwkQqQ65BWU\n/SvaxeWwaELUll264QDMSsSl+WT8+7L8ZBRu/aP/dXMYSLTljgmhFWUuGZxhNF6i\n3oPJrSgc3dezlZj3cBant0dz085XKW1Y8ASMteWX1hE5Jw5yN7E+HR/WnriHRPUj\n7+NPfPRF5gfQgRrYksD5t3MJicvdbcJ3VMwMNYUUPMTq7vS+VVo47KFGoritU0cp\nU0sNUhZEywBY0YiY49vce8cBkZFEZxs0QcN6m4ECgYEAubUSSlIzX8W5Fo7FbNN3\nh6ugBRTrllQwwf2sUC5OKus622WLYtBLiLSvetijI5jlGa9j3X2zo7ikvcdo8TZy\nhcMvjQukRjbbem6PlfBFllIrzVCzgY3Qk36UOEjI0+pzT/g4txSHMn8bkaAHpRq2\nqqT8mqmiywJioBuV1CTbQ6ECgYEAtbFagUkK/5yL8wMm86cAPSuQqd5uWvuvVdbT\n5BCk/rPIcuDt0D4py3ycxaChVNjcYxogayp3HXguxIbUXwK17DDSqvomPN1kycih\nOc71Ub3h2FJUABHSqD0rAgP8PMngwMbuS1MYDCnoAe/kKUua6ZJzd9TP20Zv+EVb\n42fkUiECgYEAiX+0BytNtn+jRzx2mNkKC33bgWe39xpm73tvdf6TCdwZPBC3X3Zy\nNsnxk7eLMvQlzRq7imdj9rjj4VAgN1jk+n1GW9xeyU4cu03ZKl84ZtB4dhBmmGn0\nIQD7paDecWmJ75AODiA46f6K3wvqHSjmTvrRvYIUctNVSs6h5O1VG4ECgYEAsf9J\ntxaj2761rCEOa+zTYxnm40OxwRiIsQOBGhDkU1I1sbWBxVzg/STbQREYfFLntX7G\n+7Xic9BloMqmC15Qc09xU2c1RrNuJfCTYlrKIoZvVslw2ZCcW41xMMxOtA7iTHmW\nwdxp1qDHVf55+6rB3MlIrcCi0SK0Vvk8CBCjsYECgYEApjCTV6gu5z0CvorE0maD\n9Nx4pbIiq4VynK2CNk0lACsX9J7ZLs48SyOGchBVXstBx0cKVBLreLLj4L2PoLj0\n90pZZ7f6cKO4egrIMDKIQAt9ozr1W6Xux470CTZsOkz054q30zYyJZcfz9aLJkxR\nRkG1lUSshIxaoOqge74g+rc=\n-----END PRIVATE KEY-----\n"""

TEST_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----\nMIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAg82tx6MqHUxUjVTS+juc\nU82egrg4zpmDKIa1nzC09nXY9D5sIlNTDHngvPhP2QkOtEmp0KFfv46MZHAwhXsL\ncs3I4BiiG5DSWIYAnkkjwF46gdigqSpdDYaPqsXc5afM6DtbgcwBaz3dt1RVccSB\nN14HgL0X17IAi6VWyB+S2eplGBOnnwtoEqfXcKI9q0MBHzRe8WQBwVtS9Xnog4R0\nGHj0z2prDSCEyYidnmKnO8H+Urskk3wyXCeDaT/8ufvnxwtke7IciVrC58QtD9LX\nqzZZ9WNmnhBfW4nXiL6RpaxYJwMi7MQFVLd3dlnucb4SM8iiX3cWjXwXLYJn/lFJ\nwQIDAQAB\n-----END PUBLIC KEY-----\n"""


@pytest.fixture(scope="session")
def test_settings(tmp_path_factory):
    base_dir = tmp_path_factory.mktemp("auth_service")

    # Postgres database built by Flyway (see `make test`); tables are never created from models.
    database_url = get_test_database_url()

    key_dir = base_dir / "keys"
    key_dir.mkdir(parents=True, exist_ok=True)

    private_path = key_dir / "private.pem"
    public_path = key_dir / "public.pem"
    private_path.write_text(TEST_PRIVATE_KEY)
    public_path.write_text(TEST_PUBLIC_KEY)

    config_data = {
        "POSTGRES_USER": "user",
        "POSTGRES_PASSWORD": "pass",
        "POSTGRES_HOST": "localhost",
        "POSTGRES_PORT": 5432,
        "POSTGRES_DB": "test_db",
        "HEALTH_DB_TIMEOUT_SECONDS": 2.0,
        "ACCESS_TOKEN_EXPIRES_MIN": 15,
        "REFRESH_TOKEN_EXPIRES_DAYS": 7,
        "REFRESH_REUSE_GRACE_SECONDS": 30,
        "JWT_PRIVATE_KEY_PATH": str(private_path),
        "JWT_PUBLIC_KEY_PATH": str(public_path),
        "JWT_KEY_ID": "test-key",
        "JWT_ISSUER": "test-suite",
        "APP_HOST": "0.0.0.0",
        "APP_PORT": 8000,
        "MAX_BODY_BYTES": 1024 * 1024,
        "SMTP_HOST": "smtp.example.com",
        "SMTP_PORT": 587,
        "SMTP_USER": "noreply@example.com",
        "SMTP_PASSWORD": "password",
        "SMTP_FROM": "noreply@example.com",
        "SMTP_USE_TLS": True,
        "SMTP_USE_AUTH": True,
        "SMTP_TIMEOUT_SECONDS": 10,
        "SUPER_ADMIN_EMAIL": "admin@example.com",
        "SUPER_ADMIN_PASSWORD": "AdminPass!1",
        "APP_URL": "https://app.test",
        "EMAIL_VERIFICATION_EXPIRES_HOURS": 48,
        "REQUIRE_VERIFIED_EMAIL": False,
        "RATE_LIMIT_VERIFICATION_EMAIL_REQUESTS": 3,
        "RATE_LIMIT_VERIFICATION_EMAIL_WINDOW_SECONDS": 900,
        "RATE_LIMIT_VERIFICATION_EMAIL_PER_ADDRESS": 5,
        "INTERNAL_SECRET": "test-internal-secret",
        "ACTIVITY_SERVICE_URL": "http://activity.test",
        "LEADERBOARD_SERVICE_URL": "http://leaderboard.test",
        "ACCOUNT_DELETION_WORKER_ENABLED": False,  # tests drive the worker directly
        "ACCOUNT_DELETION_POLL_SECONDS": 10,
        "ACCOUNT_DELETION_BATCH_SIZE": 50,
        "ACCOUNT_DELETION_RETRY_MAX_SECONDS": 600,
        "ACCOUNT_DELETION_TIMEOUT_SECONDS": 5,
        # Profile pictures: tests use the in-memory fake (avatar_store fixture), never real storage.
        "AVATAR_BUCKET": "test-avatars",
        "AVATAR_PUBLIC_BASE_URL": "https://media.test/test-avatars",
        "AVATAR_STORAGE_ENDPOINT_URL": None,
        "AVATAR_STORAGE_REGION": "us-east-1",
        "AVATAR_STORAGE_TIMEOUT_SECONDS": 5,
        "AVATAR_MAX_BYTES": 2 * 1024 * 1024,
        "AVATAR_MAX_PIXELS": 16_777_216,
        "AVATAR_MAX_PIXELS_FULL_DECODE": 9_437_184,
        "AVATAR_MAX_CONCURRENT": 2,
        "AVATAR_BUSY_TIMEOUT_SECONDS": 5,
        "AVATAR_UPLOAD_RATE_LIMIT": 10,
        "AVATAR_UPLOAD_RATE_WINDOW_SECONDS": 3600,
    }

    ConfigMapper._instance = None
    _sync_pools.clear()

    class TestDatabaseSettings(Settings):
        @property
        def database_uri(self) -> str:  # type: ignore[override]
            return database_url

    test_settings_obj = TestDatabaseSettings(**config_data)

    mapper_instance = object.__new__(ConfigMapper)
    mapper_instance._settings = test_settings_obj  # type: ignore[attr-defined]
    ConfigMapper._instance = mapper_instance

    # Prime the sync pool so that the engine is available for direct access below.
    with get_sync_session(
        test_settings_obj.database_uri,
        pool_size=test_settings_obj.DB_POOL_SIZE,
        max_overflow=test_settings_obj.DB_MAX_OVERFLOW,
        pool_timeout=test_settings_obj.DB_POOL_TIMEOUT,
        pool_recycle=test_settings_obj.DB_POOL_RECYCLE,
    ):
        pass
    yield test_settings_obj

    _sync_pools[test_settings_obj.database_uri].engine.dispose()
    _sync_pools.clear()
    ConfigMapper._instance = None
    os.environ.pop("CONFIG_FILE", None)


@pytest.fixture(autouse=True)
def clean_database(test_settings):
    engine = _sync_pools[test_settings.database_uri].engine
    with engine.begin() as conn:
        truncate_all(conn, Base.metadata)
    yield


@pytest.fixture()
def db_session(test_settings):
    SessionLocal = _sync_pools[test_settings.database_uri].SessionLocal
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(test_settings):
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    """No attempts carried over from another test (without Redis they're counted in this process)."""
    from app.utils import rate_limiter

    rate_limiter.reset()


@pytest.fixture(autouse=True)
def sent_emails(monkeypatch):
    """Every email the app sends in a test, as (to, subject, body); nothing goes to SMTP."""
    outbox: list[tuple[str, str, str]] = []
    monkeypatch.setattr("app.auth.routes.send_email", lambda to, subject, body: outbox.append((to, subject, body)))
    return outbox


@pytest.fixture(autouse=True)
def downstream_services(monkeypatch):
    """Calls the deletion worker makes to other services; unreachable unless a test says otherwise.

    ``downstream_services.handler`` decides each response (an ``httpx.Request`` -> ``httpx.Response``
    function); ``downstream_services.requests`` lists every request made. Nothing touches the network.
    """
    import httpx

    from app.services import account_deletion

    class Downstream:
        def __init__(self) -> None:
            self.requests: list[httpx.Request] = []
            self.handler = self.unreachable

        @staticmethod
        def unreachable(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("unreachable in tests", request=request)

        def _handle(self, request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return self.handler(request)

    downstream = Downstream()
    monkeypatch.setattr(
        account_deletion,
        "_http_client",
        lambda: httpx.Client(transport=httpx.MockTransport(downstream._handle), timeout=5),
    )
    return downstream


class InMemoryAvatarStorage:
    """The AvatarStorage protocol in a dict. ``fail = True`` makes every call StorageUnavailable."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.fail = False

    def _check(self) -> None:
        from app.services.avatar_storage import StorageUnavailable

        if self.fail:
            raise StorageUnavailable("avatar storage failed (test)")

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self._check()
        self.objects[key] = (data, content_type)

    def delete_prefix(self, prefix: str, keep=()) -> int:
        self._check()
        doomed = [k for k in list(self.objects) if k.startswith(prefix) and k not in keep]
        for key in doomed:
            self.objects.pop(key, None)
        return len(doomed)


@pytest.fixture(autouse=True)
def avatar_store(monkeypatch) -> InMemoryAvatarStorage:
    """Object storage for profile pictures, in memory (no SeaweedFS in tests)."""
    from app.services import avatar_storage

    store = InMemoryAvatarStorage()
    monkeypatch.setattr(avatar_storage, "_override", store)
    return store
