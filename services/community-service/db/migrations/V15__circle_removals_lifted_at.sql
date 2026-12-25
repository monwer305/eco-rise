-- Phase 4, circles (ADR 0013): an owner who lifts a removal used to delete it, and with it the
-- removed person's 30 days to report the circle. Now the row stays, marked, without the name.
ALTER TABLE circle_removals
    ADD COLUMN lifted_at timestamptz,
    ADD CONSTRAINT ck_circle_removals_lifted_unnamed CHECK (lifted_at IS NULL OR name_then IS NULL);
