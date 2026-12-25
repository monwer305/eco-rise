-- Phase 4, circles (ADR 0013): a member reports their circle, or another member of it, to us.
-- No foreign key: a report outlives a closed circle. target_ref is the membership's id, or the
-- circle's: never a user id, so it can stay when the two person ids are cleared (account
-- deletion, or the report being handled).
CREATE TABLE circle_reports (
    id               uuid        PRIMARY KEY,
    circle_id        uuid        NOT NULL,
    circle_name      varchar(40) NOT NULL,
    target_ref       uuid        NOT NULL,
    reporter_user_id uuid,
    reported_user_id uuid,
    reason           varchar(32) NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    handled_at       timestamptz,
    -- app/circles/models.py ReportReason: a new reason needs a migration here
    CONSTRAINT ck_circle_reports_reason
        CHECK (reason IN ('harassment', 'hate', 'sexual_content', 'spam', 'other')),
    CONSTRAINT ck_circle_reports_handled_unlinked
        CHECK (handled_at IS NULL OR (reporter_user_id IS NULL AND reported_user_id IS NULL))
);
CREATE UNIQUE INDEX uq_circle_reports_one_open ON circle_reports (reporter_user_id, target_ref)
    WHERE handled_at IS NULL AND reporter_user_id IS NOT NULL;
CREATE INDEX ix_circle_reports_reported_user_id ON circle_reports (reported_user_id);
