-- Awards waiting to reach the leaderboard (transactional outbox).
-- A row is written in the same transaction as its submission, so an award can't be lost when
-- RabbitMQ or the leaderboard is down: the outbox worker keeps sending it until delivery, then
-- deletes the row. The leaderboard ignores repeats of an event id (the submission id), so
-- sending one twice is harmless.
CREATE TABLE award_outbox (
    submission_id   uuid        PRIMARY KEY REFERENCES user_activities (id) ON DELETE CASCADE,
    user_id         uuid        NOT NULL,
    activity_id     uuid        NOT NULL,
    points          integer     NOT NULL CONSTRAINT ck_award_outbox_points_positive CHECK (points > 0),
    occurred_at     timestamptz NOT NULL,
    attempts        integer     NOT NULL DEFAULT 0,
    next_attempt_at timestamptz NOT NULL DEFAULT now(),
    last_error      text,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX ix_award_outbox_next_attempt_at ON award_outbox (next_attempt_at);
