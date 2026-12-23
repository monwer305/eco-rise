"""Ending a person's sessions: revoking their refresh tokens."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.models import RefreshToken


def revoke_refresh_tokens(db: Session, user_id: UUID) -> int:
    """Revoke every live refresh token of ``user_id`` (the caller commits); returns how many.

    Used by logout-all and by every password change (reset or ``PATCH /users/me``). Access
    tokens already issued stay valid until they expire (ACCESS_TOKEN_EXPIRES_MIN).
    """
    return (
        db.query(RefreshToken)
        .filter(RefreshToken.user_id == user_id, RefreshToken.revoked.is_(False))
        .update({RefreshToken.revoked: True}, synchronize_session=False)
    )
