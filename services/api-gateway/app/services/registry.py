"""One client per downstream service for the whole process.

Created on first use (after the config is loaded) and closed by the app's lifespan. Routes get
them through these functions, so tests can swap them with ``app.dependency_overrides``.
"""

from __future__ import annotations

from typing import Callable, TypeVar

from app.services.activity import ActivityClient
from app.services.auth import AuthClient
from app.services.http_client import ServiceClient
from app.services.leaderboard import LeaderboardClient

C = TypeVar("C", bound=ServiceClient)
_clients: dict[type[ServiceClient], ServiceClient] = {}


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


async def close_clients() -> None:
    """Close every client that was created (lifespan shutdown, and between tests)."""
    clients = list(_clients.values())
    _clients.clear()
    for client in clients:
        await client.aclose()
