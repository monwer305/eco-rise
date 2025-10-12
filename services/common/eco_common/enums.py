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
    AUTH_PASSWORD_RESET_REQUEST = "auth.password.reset.request"
    AUTH_PASSWORD_RESET_SUCCESS = "auth.password.reset.success"
    AUTH_PASSWORD_RESET_FAILURE = "auth.password.reset.failure"
