"""Initial leaderboard schema

Revision ID: 20250214_000001
Revises: 
Create Date: 2025-02-14 00:00:01
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20250214_000001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_scores",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("total_points", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("monthly_points", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "last_updated",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_user_scores_total_points", "user_scores", ["total_points"], unique=False)
    op.create_index("ix_user_scores_monthly_points", "user_scores", ["monthly_points"], unique=False)

    op.create_table(
        "leaderboard_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("snapshot_type", sa.String(length=32), nullable=False),
        sa.Column("data", sa.dialects.postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )


def downgrade() -> None:
    op.drop_table("leaderboard_snapshots")
    op.drop_index("ix_user_scores_monthly_points", table_name="user_scores")
    op.drop_index("ix_user_scores_total_points", table_name="user_scores")
    op.drop_table("user_scores")
