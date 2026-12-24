-- ADR 0012: one row per account deletion and step, so a new service with personal data needs
-- no migration here, and each step keeps its own attempts and error. The parent row stays the
-- unit that is claimed and backed off; steps go with it (cascade) once every step is done.
-- Holds the bare (unlinked) id, a step name, times and an error without any response body.
CREATE TABLE account_deletion_steps (
    user_id         uuid        NOT NULL REFERENCES account_deletions (user_id) ON DELETE CASCADE,
    step            text        NOT NULL,
    attempts        integer     NOT NULL DEFAULT 0,
    done_at         timestamptz,
    last_error      text        CONSTRAINT ck_account_deletion_steps_last_error_length CHECK (char_length(last_error) <= 500),
    last_attempt_at timestamptz,
    PRIMARY KEY (user_id, step)
);

-- Backfill from the per-step columns (kept, and still written, until a later migration drops
-- them; that one re-runs this statement first).
INSERT INTO account_deletion_steps (user_id, step, done_at)
SELECT d.user_id, s.step,
       CASE s.step WHEN 'activity' THEN d.activity_done_at
                   WHEN 'leaderboard' THEN d.leaderboard_done_at
                   ELSE d.avatar_done_at END
FROM account_deletions d CROSS JOIN (VALUES ('activity'), ('leaderboard'), ('avatar')) AS s (step)
ON CONFLICT DO NOTHING;
