-- The Idempotency-Key a person started the circle with, on their own membership: a repeated request
-- finds the circle it already made (ADR 0013). It goes with the row: leaving, closing, account deletion.
ALTER TABLE circle_members ADD COLUMN idempotency_key varchar(255);

CREATE UNIQUE INDEX uq_circle_members_user_id_idempotency_key
    ON circle_members (user_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
