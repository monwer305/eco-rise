"""Initial activity service schema"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20241117_000001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'submissionstatus') THEN
                CREATE TYPE submissionstatus AS ENUM ('SUBMITTED', 'APPROVED', 'REJECTED');
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'logaction') THEN
                CREATE TYPE logaction AS ENUM ('CREATED', 'UPDATED', 'APPROVED', 'REJECTED');
            END IF;
        END
        $$;
        """
    )

    op.create_table(
        "activities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("image_url", sa.String(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_activities_category", "activities", ["category"])

    op.create_table(
        "user_activities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "activity_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("activities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("proof_url", sa.String(), nullable=True),
        sa.Column("notes", sa.String(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM(
                "SUBMITTED",
                "APPROVED",
                "REJECTED",
                name="submissionstatus",
                create_type=False,
            ),
            nullable=False,
            server_default=sa.text("'SUBMITTED'"),
        ),
        sa.Column("verified_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(), nullable=True),
        sa.Column("earned_points", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "activity_id", name="uq_user_activity_once"),
    )
    op.create_index("ix_user_activity_status", "user_activities", ["status"])

    op.create_table(
        "activity_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_activity_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_activities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "action",
            postgresql.ENUM(
                "CREATED",
                "UPDATED",
                "APPROVED",
                "REJECTED",
                name="logaction",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("comment", sa.String(), nullable=True),
        sa.Column("timestamp", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("activity_logs")
    op.drop_index("ix_user_activity_status", table_name="user_activities")
    op.drop_table("user_activities")
    op.drop_index("ix_activities_category", table_name="activities")
    op.drop_table("activities")

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'logaction') THEN
                DROP TYPE logaction;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'submissionstatus') THEN
                DROP TYPE submissionstatus;
            END IF;
        END
        $$;
        """
    )
