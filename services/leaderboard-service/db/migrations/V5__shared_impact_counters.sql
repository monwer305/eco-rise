-- Phase 1, shared impact: "you're not alone". Counters of what everyone did together, per
-- activity per (UTC) day, built from the same events as the scores. See DESIGN.md.

-- Every logged activity is now an event, 0 points included (it still counts as "someone did
-- this today"). Events also keep their activity and impact, so the counters can be rebuilt.
ALTER TABLE score_events DROP CONSTRAINT ck_score_events_points_positive;
ALTER TABLE score_events ADD CONSTRAINT ck_score_events_points_non_negative CHECK (points >= 0);
ALTER TABLE score_events ADD COLUMN activity_id uuid;
ALTER TABLE score_events ADD COLUMN impact jsonb;

-- Logs and impact per activity per day. Written in the event's transaction, only when the
-- event is new, so a redelivered event never counts twice.
CREATE TABLE activity_daily_totals (
    day         date          NOT NULL,
    activity_id uuid          NOT NULL,
    logs        integer       NOT NULL DEFAULT 0,
    co2_kg      numeric(16,3) NOT NULL DEFAULT 0,
    water_l     numeric(16,3) NOT NULL DEFAULT 0,
    waste_kg    numeric(16,3) NOT NULL DEFAULT 0,
    trees       numeric(16,3) NOT NULL DEFAULT 0,
    CONSTRAINT activity_daily_totals_pkey PRIMARY KEY (day, activity_id),
    CONSTRAINT ck_activity_daily_totals_non_negative
        CHECK (logs >= 0 AND co2_kg >= 0 AND water_l >= 0 AND waste_kg >= 0 AND trees >= 0)
);

-- Who did which activity on which day, once each: "214 people biked today" counts people, not
-- logs. Only ever shown as counts; never listed (docs/product.md: private by default).
CREATE TABLE activity_daily_people (
    day         date NOT NULL,
    activity_id uuid NOT NULL,
    user_id     uuid NOT NULL,
    CONSTRAINT activity_daily_people_pkey PRIMARY KEY (day, activity_id, user_id)
);
CREATE INDEX ix_activity_daily_people_activity_day ON activity_daily_people (activity_id, day);
CREATE INDEX ix_activity_daily_people_day_user ON activity_daily_people (day, user_id);
