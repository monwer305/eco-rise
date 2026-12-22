-- Phase 2, profile picture and settings (ADR 0009).
-- settings: the person's own choices only (units, time zone, language, notifications); anything
-- not in it is the default (app/settings_model.py), so changing a default reaches everyone who
-- never chose. Validated by the API, never read as free-form.
ALTER TABLE users ADD COLUMN settings jsonb NOT NULL DEFAULT '{}'::jsonb;
-- Public URL of the re-encoded profile picture (object storage, avatars/<user_id>/<uuid>.webp).
-- Shown to other people only when visibility is public.
ALTER TABLE users ADD COLUMN avatar_url text;

-- Account deletion (ADR 0007): the profile picture is deleted from object storage by the outbox
-- worker too, so a storage outage can neither block the deletion nor lose it.
ALTER TABLE account_deletions ADD COLUMN avatar_done_at timestamptz;
