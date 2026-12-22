"""The SQLAlchemy models must describe exactly the schema the Flyway migrations build."""

import pytest

from eco_common.testing import schema_diff

from app.db.base import Base  # registers every model, including unused ActivityLog


@pytest.mark.asyncio
async def test_models_match_flyway_schema(session_factory):
    async with session_factory() as session:
        conn = await session.connection()
        diff = await conn.run_sync(schema_diff, Base.metadata)
    assert diff == [], f"Models and db/migrations disagree; add a migration or fix the model: {diff}"
