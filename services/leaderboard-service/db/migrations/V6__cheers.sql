-- Phase 1, cheers: one tap to encourage everyone who did an activity today ("12 people cheered
-- today's cyclists"). One cheer per person per activity per UTC day; only ever shown as counts.
CREATE TABLE activity_daily_cheers (
    day         date        NOT NULL,
    activity_id uuid        NOT NULL,
    user_id     uuid        NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT activity_daily_cheers_pkey PRIMARY KEY (day, activity_id, user_id)
);
CREATE INDEX ix_activity_daily_cheers_activity_day ON activity_daily_cheers (activity_id, day);
