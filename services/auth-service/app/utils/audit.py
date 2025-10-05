"""Helper functions for persisting audit trail events."""

from __future__ import annotations

from typing import Any, Mapping, Optional

from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.config_utils import ConfigMapper
from app.db import get_db
from app.enums import AuditEventType
from app.logging_config import get_logger
from app.models import AuditEvent


log = get_logger(__name__)


def record_audit_event(
    event_type: AuditEventType,
    *,
    principal_id: Optional[UUID | str] = None,
    principal_email: Optional[str] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    success: bool,
    details: Optional[Mapping[str, Any]] = None,
) -> None:
    """Persist an audit event without interrupting the request flow."""

    try:
        settings = ConfigMapper.get()
    except RuntimeError:
        log.warning("Config not initialised; skipping audit event")
        return

    event = AuditEvent(
        event_type=event_type.value,
        principal_id=str(principal_id) if principal_id is not None else None,
        principal_email=principal_email,
        ip_address=ip_address,
        user_agent=user_agent,
        success=success,
        details=dict(details) if details else None,
    )

    try:
        with get_db(settings.database_uri) as db:
            db.add(event)
    except SQLAlchemyError as exc:
        log.exception(
            "Failed to record audit event",
            extra={
                "event_type": event_type.value,
                "principal_email": principal_email,
                "ip_address": ip_address,
                "error": str(exc),
            },
        )
