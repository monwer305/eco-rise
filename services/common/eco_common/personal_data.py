"""The services that hold a person's data (ADR 0012): one list for export and account deletion.

Code, not configuration: which services hold personal data is a reviewed decision, the same in
every environment. Only the base URLs are settings (``url_setting``, named by the caller). A new
service with personal data adds one entry here, with its ``GET export_path`` and, if
``deletes``, ``DELETE /internal/users/{id}``, before it ships. ``step`` is a stable id (deletion
step name and metric label): never rename it, a renamed or merged service keeps its old one.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class PersonalDataService:
    """One service holding personal data."""

    step: str
    url_setting: str
    export_path: str
    export_key: str
    deletes: bool
    after: tuple[str, ...] = ()


# Dependencies come first: an entry's ``after`` steps are listed before it.
# Add a service only once every auth-service replica runs the registry version (after ADR 0012's
# PR D, always): an older replica knows only the old per-step columns and would skip it.
PERSONAL_DATA_SERVICES: tuple[PersonalDataService, ...] = (
    PersonalDataService("activity", "ACTIVITY_SERVICE_URL", "/activities/my/export", "activities", deletes=True),
    # After activity: no award still in activity's outbox can reach the leaderboard afterwards.
    PersonalDataService(
        "leaderboard", "LEADERBOARD_SERVICE_URL", "/leaderboard/me/export", "community", deletes=True, after=("activity",)
    ),
    # auth deletes its own rows in the request itself.
    PersonalDataService("auth", "AUTH_SERVICE_URL", "/users/me/export", "profile", deletes=False),
)

# Deletion steps auth-service runs on its own stores (profile pictures in object storage).
AUTH_LOCAL_STEPS: tuple[str, ...] = ("avatar",)


def deleting_services() -> tuple[PersonalDataService, ...]:
    """The entries auth-service asks to delete a person's data, in a valid order."""
    return tuple(service for service in PERSONAL_DATA_SERVICES if service.deletes)


# What a service does with a column holding a person's id when their account is deleted
# (ADR 0012): ``"delete"`` (the row goes), ``"anonymise"`` (the id is cleared or replaced by a
# stand-in) or ``"keep: <reason>"``. Each service's ``app/personal_data.py`` declares
# ``PERSONAL_DATA_TABLES: PersonalDataTables`` (table -> column -> action);
# ``eco_common.testing.personal_data_problems`` checks it against the migrated schema.
PersonalDataTables = Mapping[str, Mapping[str, str]]
DELETE = "delete"
ANONYMISE = "anonymise"
