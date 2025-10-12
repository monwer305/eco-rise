import datetime
import uuid

from sqlalchemy import JSON, Boolean, Column, DateTime, Index
from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base, relationship

from app.enums import UserRole

Base = declarative_base()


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
        SAEnum(UserRole, name="user_role"),
        default=UserRole.USER,
        nullable=False,
    )
    is_active = Column(Boolean, default=True)
    disabled = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime,
        default=datetime.datetime.utcnow,
        onupdate=datetime.datetime.utcnow,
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
    )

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
        user_id (UUID): Foreign key referencing the user.
        created_at (datetime): Timestamp when the token was created.
        expires_at (datetime): Expiration timestamp of the token.
        user (User): Relationship to the associated user.
    """

    __tablename__ = "refresh_tokens"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    jti = Column(String(64), nullable=False, unique=True, index=True)  # JWT ID
    token_hash = Column(String(255), nullable=False)
    revoked = Column(Boolean, default=False)
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)

    user = relationship("User", back_populates="refresh_tokens")
    __table_args__ = (UniqueConstraint("jti", name="uq_refresh_jti"),)


class AuditEvent(Base):
    """Immutable audit trail for security-sensitive flows."""

    __tablename__ = "audit_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_type = Column(String(64), nullable=False)
    principal_id = Column(UUID(as_uuid=True), nullable=True)
    principal_email = Column(String(255), nullable=True, index=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    success = Column(Boolean, nullable=False, default=False)
    details = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"<AuditEvent event_type={self.event_type} "
            f"principal_email={self.principal_email} "
            f"success={self.success} created_at={self.created_at}>"
        )
