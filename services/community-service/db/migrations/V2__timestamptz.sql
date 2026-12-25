-- Store instants with a time zone. Existing values were written as naive UTC.
ALTER TABLE user_scores
    ALTER COLUMN last_updated TYPE timestamptz USING last_updated AT TIME ZONE 'UTC';

ALTER TABLE leaderboard_snapshots
    ALTER COLUMN created_at TYPE timestamptz USING created_at AT TIME ZONE 'UTC';
