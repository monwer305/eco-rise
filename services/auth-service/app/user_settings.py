"""A person's app settings (Phase 2, ADR 0009): units, time zone, language, notifications.

Preferences only for now: nothing sends notifications yet, and nothing converts units or uses
the time zone server-side (it will fix known issue #7, "Today is a UTC day"). The apps read them.

``users.settings`` stores only what the person chose; everything else is the default below, so
a default changed later reaches everyone who never chose. ``PATCH /users/me/settings`` merges
(nested ``notifications`` too); ``null`` puts a setting back to its default.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Literal
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

Units = Literal["metric", "imperial"]
# BCP-47 short codes the apps are translated into; grows with translations.
Language = Literal["en"]


@lru_cache(maxsize=1)
def _time_zones() -> frozenset[str]:
    return frozenset(available_timezones())


def _check_time_zone(value: str | None) -> str | None:
    if value is not None and value not in _time_zones():
        raise ValueError("must be an IANA time zone name, e.g. Europe/Berlin")
    return value


class NotificationSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # StrictBool: true/false only; "yes", 1 or "true" are 422, as documented.
    cheers: StrictBool = Field(default=True, description="Someone cheered something you did")
    milestones: StrictBool = Field(default=True, description="Your own milestones")
    weekly_story: StrictBool = Field(default=True, description="The weekly story of what everyone did")
    # Opt-in (GDPR): product news by email only if the person says yes.
    product_email: StrictBool = Field(default=False, description="Product news by email (opt-in)")


class UserSettings(BaseModel):
    """The full settings, defaults filled in (what GET and PATCH return)."""

    model_config = ConfigDict(extra="forbid")

    units: Units = "metric"
    time_zone: str = Field(default="UTC", max_length=64, description="IANA name, e.g. Europe/Berlin")
    language: Language = "en"
    notifications: NotificationSettings = Field(default_factory=NotificationSettings)

    @field_validator("time_zone")
    @classmethod
    def _valid_time_zone(cls, value: str | None) -> str | None:
        return _check_time_zone(value)


class NotificationSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cheers: StrictBool | None = None
    milestones: StrictBool | None = None
    weekly_story: StrictBool | None = None
    product_email: StrictBool | None = None


class UserSettingsPatch(BaseModel):
    """A partial change: only the keys sent change; ``null`` resets one to its default."""

    model_config = ConfigDict(extra="forbid")

    units: Units | None = None
    time_zone: str | None = Field(default=None, max_length=64)
    language: Language | None = None
    notifications: NotificationSettingsPatch | None = None

    @field_validator("time_zone")
    @classmethod
    def _valid_time_zone(cls, value: str | None) -> str | None:
        return _check_time_zone(value)


def effective_settings(stored: dict[str, Any] | None) -> UserSettings:
    """The stored choices with the defaults filled in.

    Anything stored that no longer validates (a removed language, say) falls back to its default
    instead of breaking the profile.
    """
    stored = stored if isinstance(stored, dict) else {}
    values: dict[str, Any] = {}
    for key in ("units", "time_zone", "language"):
        if key in stored:
            try:
                values[key] = getattr(UserSettings.model_validate({key: stored[key]}), key)
            except ValueError:
                pass
    notifications = NotificationSettings().model_dump()
    stored_notifications = stored.get("notifications")
    if isinstance(stored_notifications, dict):
        for key, value in stored_notifications.items():
            if key in notifications and isinstance(value, bool):
                notifications[key] = value
    return UserSettings(**values, notifications=NotificationSettings(**notifications))


def merge_settings(stored: dict[str, Any] | None, patch: UserSettingsPatch) -> dict[str, Any]:
    """The new stored choices: ``stored`` with the patch's keys applied (sent ``null`` removes)."""
    result: dict[str, Any] = dict(stored) if isinstance(stored, dict) else {}
    for key in patch.model_fields_set:
        value = getattr(patch, key)
        if key == "notifications":
            if value is None:
                result.pop("notifications", None)
                continue
            current = result.get("notifications")
            notifications: dict[str, Any] = dict(current) if isinstance(current, dict) else {}
            for name in value.model_fields_set:
                flag = getattr(value, name)
                if flag is None:
                    notifications.pop(name, None)
                else:
                    notifications[name] = flag
            if notifications:
                result["notifications"] = notifications
            else:
                result.pop("notifications", None)
        elif value is None:
            result.pop(key, None)
        else:
            result[key] = value
    return result
