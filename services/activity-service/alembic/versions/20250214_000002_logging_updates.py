"""Streamline activity logging schema and introduce distributed rate limiting support."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20250214_000002"
down_revision = "20241117_000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- activities ---------------------------------------------------------
    op.add_column(
        "activities",
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("'00000000-0000-0000-0000-000000000000'"),
        ),
    )
    op.add_column(
        "activities",
        sa.Column(
            "updated_by",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("'00000000-0000-0000-0000-000000000000'"),
        ),
    )

    op.execute(
        """
        UPDATE activities
        SET updated_by = created_by
        WHERE updated_by = '00000000-0000-0000-0000-000000000000';
        """
    )

    op.alter_column("activities", "created_by", server_default=None)
    op.alter_column("activities", "updated_by", server_default=None)

    op.create_index("ix_activities_created_by", "activities", ["created_by"])
    op.create_index("ix_activities_updated_by", "activities", ["updated_by"])

    # --- user activities ----------------------------------------------------
    op.drop_index("ix_user_activity_status", table_name="user_activities")
    op.drop_column("user_activities", "status")
    op.drop_column("user_activities", "verified_by")
    op.drop_column("user_activities", "verified_at")

    op.create_index("ix_user_activities_user_id", "user_activities", ["user_id"])
    op.create_index("ix_user_activities_activity_id", "user_activities", ["activity_id"])

    op.execute("DROP TYPE IF EXISTS submissionstatus")


def downgrade() -> None:
    # --- user activities ----------------------------------------------------
    op.drop_index("ix_user_activities_activity_id", table_name="user_activities")
    op.drop_index("ix_user_activities_user_id", table_name="user_activities")

    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'submissionstatus') THEN
                CREATE TYPE submissionstatus AS ENUM ('SUBMITTED', 'APPROVED', 'REJECTED');
            END IF;
        END
        $$;
        """
    )

    op.add_column(
        "user_activities",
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
    )
    op.add_column("user_activities", sa.Column("verified_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("user_activities", sa.Column("verified_at", sa.DateTime(), nullable=True))
    op.create_index("ix_user_activity_status", "user_activities", ["status"])

    # --- activities ---------------------------------------------------------
    op.drop_index("ix_activities_updated_by", table_name="activities")
    op.drop_index("ix_activities_created_by", table_name="activities")
    op.drop_column("activities", "updated_by")
    op.drop_column("activities", "created_by")
