-- When the person actually did the activity (a log can wait in the app's offline queue):
-- created_at, the acceptance time, minus the request's done_seconds_ago. Null when the client
-- didn't say; it never means "at created_at", so old rows are not backfilled.
-- Limits, points and "today" counters keep using created_at.
ALTER TABLE user_activities ADD COLUMN done_at timestamptz;
