"""One client per downstream service for the whole process.

Created on first use (after the config is loaded) and closed by the app's lifespan. Routes get
them through these functions, so tests can swap them with ``app.dependency_overrides``.
"""

from __future__ import annotations

from typing import Callable, TypeVar

from app.services.activity import ActivityClient
from app.services.activity_names import ActivityNames
from app.services.auth import AuthClient
from app.services.http_client import ServiceClient
from app.services.leaderboard import LeaderboardClient

C = TypeVar("C", bound=ServiceClient)
_clients: dict[type[ServiceClient], ServiceClient] = {}
_activity_names: ActivityNames | None = None


def _get(cls: type[C], factory: Callable[[], C]) -> C:
    client = _clients.get(cls)
    if client is None:
        client = _clients[cls] = factory()
    return client  # type: ignore[return-value]


def get_auth_client() -> AuthClient:
    return _get(AuthClient, AuthClient)


def get_activity_client() -> ActivityClient:
    return _get(ActivityClient, ActivityClient)


def get_leaderboard_client() -> LeaderboardClient:
    return _get(LeaderboardClient, LeaderboardClient)


def get_activity_names() -> ActivityNames:
    """The cache of listed activities' titles and categories (community feed)."""
    global _activity_names  # pylint: disable=global-statement
    if _activity_names is None:
        _activity_names = ActivityNames(get_activity_client())
    return _activity_names


async def close_clients() -> None:
    """Close every client that was created (lifespan shutdown, and between tests); the names
    cache goes with them."""
    global _activity_names  # pylint: disable=global-statement
    _activity_names = None
    clients = list(_clients.values())
    _clients.clear()
    for client in clients:
        await client.aclose()
