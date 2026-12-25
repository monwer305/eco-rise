-- Phase 2, data export and account deletion (ADR 0007): both look up one person's rows in the
-- shared counters' tables by user id alone, which the existing (day, ...) indexes don't serve.
CREATE INDEX ix_activity_daily_people_user_id ON activity_daily_people (user_id);
CREATE INDEX ix_activity_daily_cheers_user_id ON activity_daily_cheers (user_id);
