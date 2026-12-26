import datetime
import uuid

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, Index
from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import declarative_base, relationship

from app.enums import UserRole

Base = declarative_base()


def utcnow() -> datetime.datetime:
    """Timezone-aware 'now' for timestamptz columns."""
    return datetime.datetime.now(datetime.UTC)


class User(Base):
    """
    Represents an authenticated principal within the platform.

    Attributes:
        id (UUID): Primary key for the user.
        email (str): Unique email address of the user.
        password_hash (str): Bcrypt hashed password for authentication.
        display_name (str | None): Friendly display name.
        role (UserRole): Role of the user ("user", "org_admin", "super_admin").
        is_active (bool): Indicates if the user account is active.
        disabled (bool): Indicates if the user account is disabled.
        created_at (datetime): Timestamp of user creation.
        updated_at (datetime): Timestamp of last user update.
        refresh_tokens (List[RefreshToken]): Associated refresh tokens for the user.
    """

    __tablename__ = "users"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    display_name = Column(String(255), nullable=True)
    role = Column(
        # Postgres enum labels are the lowercase values ('user', ...), not the member names.
        SAEnum(
            UserRole,
            name="user_role",
            values_callable=lambda enum: [member.value for member in enum],
            create_type=False,
        ),
        default=UserRole.USER,
        nullable=False,
    )
    # eco_common.enums.Visibility: named to others, or counted only (the default)
    visibility = Column(String(16), nullable=False, default="anonymous", server_default="anonymous")
    email_verified_at = Column(DateTime(timezone=True), nullable=True)  # set by /auth/verify-email
    # The person's own choices only; the rest are defaults (app/user_settings.py, ADR 0009)
    settings = Column(JSONB, nullable=False, default=dict, server_default="{}")
    # Public URL of the re-encoded picture; shown to others only when visibility is public
    avatar_url = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    disabled = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )
    created_by = Column(UUID(as_uuid=True), nullable=True)
    updated_by = Column(UUID(as_uuid=True), nullable=True)

    refresh_tokens = relationship(
        "RefreshToken", back_populates="user", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_users_created_by", "created_by"),
        Index("ix_users_updated_by", "updated_by"),
        CheckConstraint("visibility IN ('anonymous', 'public')", name="ck_users_visibility"),
    )

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None

    @property
    def roles(self) -> list[UserRole]:
        """Expose the single stored role as a list for downstream logic."""

        if self.role is None:
            return []
        if isinstance(self.role, UserRole):
            return [self.role]
        # Persisted values should already be enum instances, but guard anyway.
        return [UserRole(self.role)]

    @roles.setter
    def roles(self, values: list[UserRole] | list[str]) -> None:
        """Update the user's primary role from a collection."""

        if not values:
            return
        first = values[0]
        if isinstance(first, UserRole):
            self.role = first
        else:
            self.role = UserRole(first)


class RefreshToken(Base):
    """
    Represents a refresh token for user authentication.

    Attributes:
        id (UUID): Primary key.
        jti (str): JWT ID, unique identifier for the token.
        token_hash (str): Hashed value of the refresh token.
        revoked (bool): Indicates if the token is revoked.
        family_id (UUID): The login it descends from; a rotation keeps it (ADR 0008).
        rotated_at (datetime | None): When it was exchanged for a new token; None when it is
            live or was revoked otherwise (logout, password change).
        user_id (UUID): Foreign key referencing the user.
        created_at (datetime): Timestamp when the token was created.
        expires_at (datetime): Expiration timestamp of the token.
        user (User): Relationship to the associated user.
    """

    __tablename__ = "refresh_tokens"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    jti = Column(String(64), nullable=False)  # JWT ID; unique via uq_refresh_jti
    token_hash = Column(String(255), nullable=False)
    revoked = Column(Boolean, default=False, nullable=False)
    family_id = Column(
        UUID(as_uuid=True), default=uuid.uuid4, server_default=text("gen_random_uuid()"), nullable=False
    )
    rotated_at = Column(DateTime(timezone=True), nullable=True)
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)

    user = relationship("User", back_populates="refresh_tokens")
    __table_args__ = (
        UniqueConstraint("jti", name="uq_refresh_jti"),
        Index("ix_refresh_tokens_family_id", "family_id"),
    )


class AuditEvent(Base):
    """Immutable audit trail for security-sensitive flows."""

    __tablename__ = "audit_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_type = Column(String(64), nullable=False, index=True)
    principal_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    principal_email = Column(String(255), nullable=True, index=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    success = Column(Boolean, nullable=False, default=False)
    details = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            "<AuditEvent event_type={0} principal_email={1} success={2} created_at={3}>"
        ).format(self.event_type, self.principal_email, self.success, self.created_at)


class AccountDeletion(Base):
    """A deleted account whose data other services still have to delete (outbox, ADR 0007).

    Written in the same transaction as the account's deletion; the worker in
    ``app.services.account_deletion`` works off its ``steps`` (the services in
    ``eco_common.personal_data`` and the profile picture) and deletes the row once all are done.
    """

    __tablename__ = "account_deletions"
    __table_args__ = (Index("ix_account_deletions_next_attempt_at", "next_attempt_at"),)

    user_id = Column(UUID(as_uuid=True), primary_key=True)
    requested_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_error = Column(Text, nullable=True)
    # The per-step columns below are replaced by ``steps`` (ADR 0012) and still written until a
    # later migration drops them, so an older replica or a rollback loses nothing.
    activity_done_at = Column(DateTime(timezone=True), nullable=True)
    leaderboard_done_at = Column(DateTime(timezone=True), nullable=True)
    avatar_done_at = Column(DateTime(timezone=True), nullable=True)  # profile picture (ADR 0009)
    steps = relationship(
        "AccountDeletionStep", cascade="all, delete-orphan", passive_deletes=True, lazy="selectin"
    )


class AccountDeletionStep(Base):
    """One step of an account deletion (ADR 0012): a service asked, or auth's own picture store."""

    __tablename__ = "account_deletion_steps"
    __table_args__ = (
        CheckConstraint("char_length(last_error) <= 500", name="ck_account_deletion_steps_last_error_length"),
    )

    user_id = Column(
        UUID(as_uuid=True), ForeignKey("account_deletions.user_id", ondelete="CASCADE"), primary_key=True
    )
    step = Column(Text, primary_key=True)
    attempts = Column(Integer, nullable=False, default=0)
    done_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    last_attempt_at = Column(DateTime(timezone=True), nullable=True)
