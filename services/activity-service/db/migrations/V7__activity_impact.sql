-- Phase 1, shared impact: what an activity is worth in real units, and what each log added.
-- activities.impact: per-metric definition (see app/services/impact.py), e.g.
--   {"co2_kg": {"per": "distance_km", "amount": 0.21}, "trees": 1}
ALTER TABLE activities ADD COLUMN impact JSONB;

-- user_activities.impact: computed when logged and kept, like earned_points, e.g. {"co2_kg": 2.52}
ALTER TABLE user_activities ADD COLUMN impact JSONB;

-- Every logged activity reaches the shared counters, including ones worth 0 points
-- (it still counts as "someone did this today"). The outbox carries the impact too.
ALTER TABLE award_outbox ADD COLUMN impact JSONB;
ALTER TABLE award_outbox DROP CONSTRAINT ck_award_outbox_points_positive;
ALTER TABLE award_outbox ADD CONSTRAINT ck_award_outbox_points_non_negative CHECK (points >= 0);
