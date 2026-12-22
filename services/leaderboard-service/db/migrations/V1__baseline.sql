-- Baseline: the schema exactly as the last Alembic revision (20250214_000001) left it.
-- Databases created with Alembic are adopted with `flyway baseline -baselineVersion=1`;
-- new databases run this file. Do not edit: fix things in later versions.

CREATE TABLE user_scores (
    user_id        uuid                    NOT NULL,
    total_points   integer DEFAULT 0       NOT NULL,
    monthly_points integer DEFAULT 0       NOT NULL,
    last_updated   timestamp DEFAULT now() NOT NULL,
    CONSTRAINT user_scores_pkey PRIMARY KEY (user_id)
);
CREATE INDEX ix_user_scores_monthly_points ON user_scores (monthly_points);
CREATE INDEX ix_user_scores_total_points ON user_scores (total_points);

CREATE TABLE leaderboard_snapshots (
    id            uuid                    NOT NULL,
    period_start  date,
    period_end    date,
    snapshot_type varchar(32)             NOT NULL,
    data          jsonb                   NOT NULL,
    created_at    timestamp DEFAULT now() NOT NULL,
    CONSTRAINT leaderboard_snapshots_pkey PRIMARY KEY (id)
);
