"""One client per downstream service for the whole process.

Created on first use (after the config is loaded) and closed by the app's lifespan. Routes get
them through these functions, so tests can swap them with ``app.dependency_overrides``.
"""

from __future__ import annotations

from typing import Callable, TypeVar

from eco_common.personal_data import PersonalDataService

from app.config_utils import ConfigMapper
from app.services.activity import ActivityClient
from app.services.activity_names import ActivityNames
from app.services.auth import AuthClient
from app.services.community_goal import GoalCache
from app.services.community_recent import RecentCache
from app.services.http_client import ServiceClient
from app.services.leaderboard import LeaderboardClient

C = TypeVar("C", bound=ServiceClient)
_clients: dict[type[ServiceClient], ServiceClient] = {}
_activity_names: ActivityNames | None = None
_goal_cache: GoalCache | None = None
_recent_cache: RecentCache | None = None
_step_clients: dict[str, ServiceClient] = {}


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


def get_goal_cache() -> GoalCache:
    """The community goal, kept for a short while (GET /v1/community/goal, a log's contribution)."""
    global _goal_cache  # pylint: disable=global-statement
    if _goal_cache is None:
        _goal_cache = GoalCache(get_leaderboard_client())
    return _goal_cache


def get_recent_cache() -> RecentCache:
    """Recent activity on Together, kept for a short while (GET /v1/community/recent)."""
    global _recent_cache  # pylint: disable=global-statement
    if _recent_cache is None:
        _recent_cache = RecentCache(get_leaderboard_client())
    return _recent_cache


def personal_data_client(service: PersonalDataService) -> ServiceClient:
    """The client for a personal-data registry entry (ADR 0012): the pooled client of a service
    the gateway already talks to, else a plain one on the entry's ``url_setting``."""
    known: dict[str, Callable[[], ServiceClient]] = {
        "auth": get_auth_client,
        "activity": get_activity_client,
        "leaderboard": get_leaderboard_client,
    }
    if service.step in known:
        return known[service.step]()
    client = _step_clients.get(service.step)
    if client is None:
        url = getattr(ConfigMapper.get(), service.url_setting)
        client = _step_clients[service.step] = ServiceClient(url, name=service.step)
    return client


async def close_clients() -> None:
    """Close every client that was created (lifespan shutdown, and between tests); the names,
    goal and recent caches go with them."""
    global _activity_names, _goal_cache, _recent_cache  # pylint: disable=global-statement
    _activity_names = _goal_cache = _recent_cache = None
    clients = [*_clients.values(), *_step_clients.values()]
    _clients.clear()
    _step_clients.clear()
    for client in clients:
        await client.aclose()
