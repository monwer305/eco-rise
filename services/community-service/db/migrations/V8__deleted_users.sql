-- Account deletion (ADR 0007), review round 1: a tombstone per deleted account. Score events
-- for these ids are ignored (a late, redelivered or replayed award must not bring a deleted
-- person back) and they can't cheer. Only the id and when: nothing else about the person.
CREATE TABLE deleted_users (
    user_id    uuid        PRIMARY KEY,
    deleted_at timestamptz NOT NULL DEFAULT now()
);
