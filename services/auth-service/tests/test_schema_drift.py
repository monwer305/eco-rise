"""The SQLAlchemy models must describe exactly the schema the Flyway migrations build."""

from eco_common.db import _sync_pools
from eco_common.testing import schema_diff

from app.models import Base


def test_models_match_flyway_schema(test_settings):
    engine = _sync_pools[test_settings.database_uri].engine
    with engine.connect() as conn:
        diff = schema_diff(conn, Base.metadata)
    assert diff == [], f"Models and db/migrations disagree; add a migration or fix the model: {diff}"
