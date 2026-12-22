-- The model declares JSONB on Postgres, but the Alembic history created plain JSON.
ALTER TABLE activities
    ALTER COLUMN metadata_schema TYPE jsonb USING metadata_schema::jsonb,
    ALTER COLUMN scoring_rule TYPE jsonb USING scoring_rule::jsonb;

ALTER TABLE user_activities
    ALTER COLUMN attributes TYPE jsonb USING attributes::jsonb;
