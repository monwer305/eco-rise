-- Activity points are never negative (the API rejects them from now on).
-- Clamp any negative value saved before this check existed, then enforce it.
UPDATE activities SET points = 0 WHERE points < 0;

ALTER TABLE activities
    ADD CONSTRAINT ck_activities_points_non_negative CHECK (points >= 0);
