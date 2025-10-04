import datetime
import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    String,
    UniqueConstraint,
)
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

    refresh_tokens = relationship(
        "RefreshToken", back_populates="user", cascade="all, delete-orphan"
    )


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
