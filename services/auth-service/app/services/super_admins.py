"""Never leave the system without an active super admin (known issue #10).

Every path that can take the ``super_admin`` role away from an active account (deleting the
account, changing its role) calls ``ensure_not_last_super_admin`` first, in its own transaction.
It locks the rows of every active super admin (``SELECT ... FOR UPDATE``, ordered by id so two
callers always lock in the same order and never deadlock) and only then counts them. The locks
are held until the caller commits or rolls back, so two super admins demoting each other, or
both deleting their accounts at once, are serialised: the second one sees the first one's
change and is refused.

An account counts as an active super admin when it has the role, ``is_active`` and is not
``disabled``: the accounts that can actually log in and act as one.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from eco_common.errors import api_error

from app.enums import UserRole
from app.logging_config import get_logger
from app.models import User

log = get_logger(__name__)

LAST_SUPER_ADMIN_CODE = "last_super_admin"
LAST_SUPER_ADMIN_MESSAGE = "This is the only super admin. Make someone else a super admin first."


def lock_active_super_admin_ids(db: Session) -> list[UUID]:
    """Ids of every active super admin, their rows locked until the transaction ends."""
    return list(
        db.execute(
            select(User.id)
            .where(
                User.role == UserRole.SUPER_ADMIN,
                User.is_active.is_(True),
                User.disabled.is_(False),
            )
            .order_by(User.id)
            .with_for_update()
        ).scalars()
    )


def ensure_not_last_super_admin(db: Session, user_id: UUID) -> None:
    """Refuse (409 ``last_super_admin``) to remove ``user_id``'s super-admin powers if no other
    active super admin would remain. Call it before the change, in the same transaction."""
    super_admin_ids = lock_active_super_admin_ids(db)
    if user_id in super_admin_ids and len(super_admin_ids) == 1:
        log.info("Refused to remove the last super admin", extra={"user_id": str(user_id)})
        raise api_error(status.HTTP_409_CONFLICT, LAST_SUPER_ADMIN_CODE, LAST_SUPER_ADMIN_MESSAGE)
