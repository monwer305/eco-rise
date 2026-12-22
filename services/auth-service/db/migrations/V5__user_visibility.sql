-- Phase 1, privacy settings: whether a person may be shown by name to others (leaderboards).
-- Private by default: everyone, existing users included, starts anonymous (counted, never named).
ALTER TABLE users ADD COLUMN visibility VARCHAR(16) NOT NULL DEFAULT 'anonymous';
ALTER TABLE users ADD CONSTRAINT ck_users_visibility CHECK (visibility IN ('anonymous', 'public'));
