-- 1. Idempotent scoring: every award is recorded once, keyed by the producer's event id
--    (the activity submission id). A redelivered message or retried HTTP call is a no-op.
CREATE TABLE score_events (
    event_id    uuid        NOT NULL,
    user_id     uuid        NOT NULL,
    points      integer     NOT NULL,
    source      varchar(64) NOT NULL,
    occurred_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT score_events_pkey PRIMARY KEY (event_id),
    CONSTRAINT ck_score_events_points_positive CHECK (points > 0)
);
CREATE INDEX ix_score_events_user_id ON score_events (user_id);
CREATE INDEX ix_score_events_occurred_at ON score_events (occurred_at);

-- 2. Monthly points never reset before. Each row now records which month its monthly_points
--    belong to; the monthly board only counts rows for the current month, and the first award
--    in a new month starts the counter again.
ALTER TABLE user_scores
    ADD COLUMN monthly_period date NOT NULL DEFAULT date_trunc('month', now())::date;

-- Best available guess for existing rows: the month they were last updated.
UPDATE user_scores
SET monthly_period = date_trunc('month', last_updated AT TIME ZONE 'UTC')::date;

DROP INDEX ix_user_scores_monthly_points;
CREATE INDEX ix_user_scores_monthly ON user_scores (monthly_period, monthly_points);

ALTER TABLE user_scores
    ADD CONSTRAINT ck_user_scores_points_non_negative CHECK (total_points >= 0 AND monthly_points >= 0);
