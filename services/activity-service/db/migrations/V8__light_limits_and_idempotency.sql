-- Phase 1, light limits: an activity can cap how often one person logs it, so a habit is
-- counted, not a burst of taps. Both are optional; NULL means no limit.
--   daily_limit: logs per person per UTC day (>= 1)
--   cooldown_seconds: minimum time between two logs of it by the same person (0..7 days)
ALTER TABLE activities ADD COLUMN daily_limit INTEGER;
ALTER TABLE activities ADD COLUMN cooldown_seconds INTEGER;
ALTER TABLE activities ADD CONSTRAINT ck_activities_daily_limit_positive
    CHECK (daily_limit IS NULL OR daily_limit >= 1);
ALTER TABLE activities ADD CONSTRAINT ck_activities_cooldown_range
    CHECK (cooldown_seconds IS NULL OR (cooldown_seconds >= 0 AND cooldown_seconds <= 604800));

-- Idempotency: a client sends an Idempotency-Key with a log; a retry with the same key returns
-- the first submission instead of counting twice. Unique per user.
ALTER TABLE user_activities ADD COLUMN idempotency_key VARCHAR(255);
CREATE UNIQUE INDEX uq_user_activities_user_idempotency_key
    ON user_activities (user_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

-- The limit checks look up one person's recent logs of one activity.
CREATE INDEX ix_user_activities_user_activity_created
    ON user_activities (user_id, activity_id, created_at);
