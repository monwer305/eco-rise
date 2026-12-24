-- Account deletion (ADR 0007): a tombstone per deleted account, written by
-- DELETE /internal/users/{id} with the deletion. A log or favourites change whose token check
-- passed just before the account went, but which reaches the per-person lock after the deletion,
-- is refused (known issues #11, #35). Only the id and when: nothing else about the person.
CREATE TABLE deleted_users (
    user_id    uuid        PRIMARY KEY,
    deleted_at timestamptz NOT NULL DEFAULT now()
);
