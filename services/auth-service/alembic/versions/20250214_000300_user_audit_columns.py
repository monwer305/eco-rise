"""Add created_by and updated_by tracking columns on users

Revision ID: 20250214_000300
Revises: 202411171215
Create Date: 2025-02-14 00:03:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20250214_000300"
down_revision = "202411171215"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
    )

    op.execute("UPDATE users SET created_by = id WHERE created_by IS NULL")
    op.execute("UPDATE users SET updated_by = id WHERE updated_by IS NULL")

    op.create_index("ix_users_created_by", "users", ["created_by"])
    op.create_index("ix_users_updated_by", "users", ["updated_by"])


def downgrade() -> None:
    op.drop_index("ix_users_updated_by", table_name="users")
    op.drop_index("ix_users_created_by", table_name="users")
    op.drop_column("users", "updated_by")
    op.drop_column("users", "created_by")
