"""unique activity title and allow repeat submissions"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "c61ef9207f1f"
down_revision = "20250214_000002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    connection.execute(
        sa.text(
            """
            WITH ranked AS (
                SELECT id,
                       ROW_NUMBER() OVER (PARTITION BY lower(title) ORDER BY created_at, id) AS rn
                FROM activities
            )
            DELETE FROM activities
            WHERE id IN (SELECT id FROM ranked WHERE rn > 1);
            """
        )
    )
    op.create_index(
        "uq_activities_title_lower",
        "activities",
        [sa.text("lower(title)")],
        unique=True,
    )
    op.add_column("activities", sa.Column("metadata_schema", sa.JSON(), nullable=True))
    op.add_column("activities", sa.Column("scoring_rule", sa.JSON(), nullable=True))
    op.add_column("user_activities", sa.Column("attributes", sa.JSON(), nullable=True))
    op.drop_constraint("uq_user_activity_once", "user_activities", type_="unique")


def downgrade() -> None:
    op.create_unique_constraint(
        "uq_user_activity_once",
        "user_activities",
        ["user_id", "activity_id"],
    )
    op.drop_column("user_activities", "attributes")
    op.drop_column("activities", "scoring_rule")
    op.drop_column("activities", "metadata_schema")
    op.drop_index("uq_activities_title_lower", table_name="activities")
