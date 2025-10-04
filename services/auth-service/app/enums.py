"""Shared enumeration definitions for the auth service."""

from enum import Enum


class UserRole(str, Enum):
    """Role identifiers recognised by the auth service."""

    USER = "user"
    ORG_ADMIN = "org_admin"
    SUPER_ADMIN = "super_admin"
