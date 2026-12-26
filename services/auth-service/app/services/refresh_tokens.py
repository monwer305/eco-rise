"""Ending a person's sessions: revoking their refresh tokens.

Lock order (known issue #16): everything that issues, rotates or revokes refresh tokens takes the
person's row first (``lock_user``; account deletion takes it ``FOR UPDATE``), then touches tokens.
Locking the token alone isn't enough: a password change's bulk UPDATE can't see the token a
refresh in flight is about to insert. Never hash a password while holding the lock.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.config_utils import ConfigMapper
from app.models import RefreshToken, User, utcnow


def lock_user(db: Session, user_id: UUID) -> User | None:
    """The person's row as committed now, locked until the transaction ends; None if it's gone."""
    return (
        db.query(User)
        .filter(User.id == user_id)
        .with_for_update(key_share=True)  # FOR NO KEY UPDATE
        .populate_existing()
        .first()
    )


def find_refresh_token(db: Session, user_id: UUID, jti: str | None, token_hash: str) -> RefreshToken | None:
    """The stored token, only if the hash matches too. Call ``lock_user`` first."""
    return (
        db.query(RefreshToken)
        .filter(RefreshToken.jti == jti, RefreshToken.user_id == user_id, RefreshToken.token_hash == token_hash)
        .first()
    )


def is_reuse(token: RefreshToken) -> bool:
    """Whether presenting ``token`` means that someone kept a copy: it was exchanged for a new
    one longer than REFRESH_REUSE_GRACE_SECONDS ago. Within the grace it's two tabs racing, or a
    retry after a lost answer. Tokens revoked any other way are never a reuse."""
    if token.rotated_at is None:
        return False
    grace = ConfigMapper.get().REFRESH_REUSE_GRACE_SECONDS
    return grace == 0 or utcnow() - token.rotated_at >= timedelta(seconds=grace)


def revoke_family(db: Session, token: RefreshToken) -> int:
    """Revoke every live token of the login ``token`` came from (the caller commits); how many."""
    return (
        db.query(RefreshToken)
        .filter(RefreshToken.family_id == token.family_id, RefreshToken.revoked.is_(False))
        .update({RefreshToken.revoked: True}, synchronize_session=False)
    )


def revoke_refresh_tokens(db: Session, user_id: UUID) -> int:
    """Revoke every live refresh token of ``user_id`` (the caller commits); returns how many.

    Used by logout-all and by every password change (reset or ``PATCH /users/me``), after
    ``lock_user``. Access tokens already issued stay valid until they expire
    (ACCESS_TOKEN_EXPIRES_MIN).
    """
    return (
        db.query(RefreshToken)
        .filter(RefreshToken.user_id == user_id, RefreshToken.revoked.is_(False))
        .update({RefreshToken.revoked: True}, synchronize_session=False)
    )
