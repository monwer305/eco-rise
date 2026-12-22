-- Phase 2, account deletion (ADR 0007). auth-service deletes a person's account at once; their
-- data in activity-service and leaderboard-service is deleted by those services when auth-service
-- asks them (DELETE /internal/users/{id}). This outbox keeps asking until both have done it,
-- written in the same transaction as the account's deletion so a request can't be lost.
-- A row holds no personal data besides the (now unlinked) id, and is deleted once both are done.
CREATE TABLE account_deletions (
    user_id             uuid        PRIMARY KEY,
    requested_at        timestamptz NOT NULL DEFAULT now(),
    attempts            integer     NOT NULL DEFAULT 0,
    next_attempt_at     timestamptz NOT NULL DEFAULT now(),
    last_error          text,
    activity_done_at    timestamptz,
    leaderboard_done_at timestamptz
);

CREATE INDEX ix_account_deletions_next_attempt_at ON account_deletions (next_attempt_at);

-- Export and deletion look up a person's audit events by id (by email there is an index already).
CREATE INDEX ix_audit_events_principal_id ON audit_events (principal_id);
