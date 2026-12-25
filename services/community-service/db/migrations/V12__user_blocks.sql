-- Phase 4, circles (ADR 0013): who blocked whom. Between two people, so not tied to the circle where
-- it happened. name_then is the name as the blocker saw it at that moment, never looked up again.
CREATE TABLE user_blocks (
    id              uuid         PRIMARY KEY,
    blocker_user_id uuid         NOT NULL,
    blocked_user_id uuid         NOT NULL,
    name_then       varchar(255),
    created_at      timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT uq_user_blocks_blocker_user_id_blocked_user_id UNIQUE (blocker_user_id, blocked_user_id),
    CONSTRAINT ck_user_blocks_two_people CHECK (blocker_user_id <> blocked_user_id)
);
CREATE INDEX ix_user_blocks_blocked_user_id ON user_blocks (blocked_user_id);
