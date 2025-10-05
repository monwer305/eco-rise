"""Shared enumeration definitions for the auth service."""

from enum import Enum


class UserRole(str, Enum):
    """Role identifiers recognised by the auth service."""

    USER = "user"
    ORG_ADMIN = "org_admin"
    SUPER_ADMIN = "super_admin"


class AuditEventType(str, Enum):
    """Audit event types captured for monitoring and forensics."""

    AUTH_LOGIN_FAILURE = "auth.login.failure"
    AUTH_PASSWORD_RESET_REQUEST = "auth.password.reset.request"
    AUTH_PASSWORD_RESET_SUCCESS = "auth.password.reset.success"
    AUTH_PASSWORD_RESET_FAILURE = "auth.password.reset.failure"
