-- Refresh-token families (ADR 0008, known issues #15 and #16).
-- family_id: one per login; a rotation stays in it, so a whole session can be ended at once.
-- The volatile default gives every existing row its own family, and stays so that a replica still
-- running the previous code can insert during a deploy. This rewrites the (small) table.
ALTER TABLE refresh_tokens ADD COLUMN family_id uuid NOT NULL DEFAULT gen_random_uuid();
-- When the token was exchanged for a new one; NULL when it is live, or was revoked by a logout or
-- a password change. Tokens rotated before this migration stay NULL: never taken for a reuse.
ALTER TABLE refresh_tokens ADD COLUMN rotated_at timestamptz;
CREATE INDEX ix_refresh_tokens_family_id ON refresh_tokens (family_id);
