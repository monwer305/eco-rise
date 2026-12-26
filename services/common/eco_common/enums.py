"""Shared enumerations for EcoRise services."""

from __future__ import annotations

from enum import StrEnum


class UserRole(StrEnum):
    """Role identifiers recognised across services."""

    USER = "user"
    ORG_ADMIN = "org_admin"
    SUPER_ADMIN = "super_admin"


class AuditEventType(StrEnum):
    """Audit event types captured for monitoring and forensics."""

    AUTH_LOGIN_FAILURE = "auth.login.failure"
    AUTH_REFRESH_REUSE = "auth.refresh.reuse"
    AUTH_ACCOUNT_DELETION_FAILURE = "auth.account.deletion.failure"
    AUTH_PASSWORD_CHANGE_SUCCESS = "auth.password.change.success"
    AUTH_PASSWORD_CHANGE_FAILURE = "auth.password.change.failure"
    AUTH_PASSWORD_RESET_REQUEST = "auth.password.reset.request"
    AUTH_PASSWORD_RESET_SUCCESS = "auth.password.reset.success"
    AUTH_PASSWORD_RESET_FAILURE = "auth.password.reset.failure"


class ImpactMetric(StrEnum):
    """Real-world impact units an activity can contribute (Phase 1, docs/roadmap.md).

    Shared by activity-service (which computes a submission's impact) and community-service
    (which adds everyone's up). Adding a metric is a cross-service change: a migration in the
    leaderboard's counters table, and the apps' labels.
    """

    CO2_KG = "co2_kg"  # greenhouse gas avoided, kg CO₂-equivalent
    WATER_L = "water_l"  # water saved, litres
    WASTE_KG = "waste_kg"  # waste diverted or collected, kg
    TREES = "trees"  # trees planted


IMPACT_METRICS: tuple[str, ...] = tuple(metric.value for metric in ImpactMetric)


class Visibility(StrEnum):
    """How a person appears to others (Phase 1 privacy settings, docs/product.md).

    Owned by auth-service; community-service asks for it when showing rankings. Everyone is
    counted in the shared numbers either way; visibility only decides whether they're named.
    Groups ("visible to my circles") come with Phase 4.
    """

    ANONYMOUS = "anonymous"  # counted, never named (the default: private by default)
    PUBLIC = "public"  # may be shown by display name, e.g. on leaderboards
