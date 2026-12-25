-- Phase 4, circles (ADR 0013): how many logs a circle's members added to a week. week_start is the
-- Monday in the circle's time zone; added_on the circle's local day the log was counted, which
-- decides who may see it and is never returned. No row says whose log it was.
CREATE TABLE circle_week_totals (
    circle_id  uuid    NOT NULL,
    week_start date    NOT NULL,
    added_on   date    NOT NULL,
    logs       integer NOT NULL,
    CONSTRAINT circle_week_totals_pkey PRIMARY KEY (circle_id, week_start, added_on),
    CONSTRAINT fk_circle_week_totals_circle_id
        FOREIGN KEY (circle_id) REFERENCES circles (id) ON DELETE CASCADE,
    CONSTRAINT ck_circle_week_totals_logs CHECK (logs >= 0)
);

-- Circles that already have three members start counting at their next local midnight, as they
-- would have if this had existed when the third joined. No pair can have agreed yet. A time zone
-- Postgres doesn't know is skipped, not a failed migration: it starts at the next change of members.
UPDATE circles c
SET counting_since = ((now() AT TIME ZONE z.name)::date + 1)::timestamp AT TIME ZONE z.name
FROM pg_timezone_names z
WHERE z.name = c.time_zone
  AND c.counting_since IS NULL
  AND (SELECT count(*) FROM circle_members m WHERE m.circle_id = c.id) >= 3;
