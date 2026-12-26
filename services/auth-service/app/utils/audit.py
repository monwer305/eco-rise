"""Helper functions for persisting audit trail events."""

from __future__ import annotations

from typing import Any, Mapping

from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config_utils import ConfigMapper
from app.db import get_db
from app.enums import AuditEventType
from app.logging_config import get_logger
from app.models import AuditEvent


log = get_logger(__name__)


def add_audit_event(
    db: Session,
    event_type: AuditEventType,
    *,
    principal_id: UUID | str | None = None,
    principal_email: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    success: bool,
    details: Mapping[str, Any] | None = None,
) -> None:
    """Add an event to the caller's transaction. While that holds the person's row lock, an
    account deletion waits for the event and clears it too (ADR 0007)."""
    db.add(
        AuditEvent(
            event_type=event_type.value,
            principal_id=str(principal_id) if principal_id is not None else None,
            principal_email=principal_email,
            ip_address=ip_address,
            # Cut to the column: a long header must not make the caller's transaction fail.
            user_agent=user_agent[:255] if user_agent else user_agent,
            success=success,
            details=dict(details) if details else None,
        )
    )


def record_audit_event(
    event_type: AuditEventType,
    *,
    principal_id: UUID | str | None = None,
    principal_email: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    success: bool,
    details: Mapping[str, Any] | None = None,
) -> None:
    """Persist an audit event without interrupting the request flow."""

    try:
        settings = ConfigMapper.get()
    except RuntimeError:
        log.warning("Config not initialised; skipping audit event")
        return

    try:
        with get_db(settings.database_uri) as db:
            add_audit_event(
                db,
                event_type,
                principal_id=principal_id,
                principal_email=principal_email,
                ip_address=ip_address,
                user_agent=user_agent,
                success=success,
                details=details,
            )
    except SQLAlchemyError as exc:
        # Not log.exception / str(exc): SQLAlchemy errors quote the row, email included (#14).
        log.error(
            "Failed to record audit event",
            extra={
                "event_type": event_type.value,
                "principal_id": str(principal_id) if principal_id is not None else None,
                "ip_address": ip_address,
                "error": type(exc).__name__,
            },
        )
