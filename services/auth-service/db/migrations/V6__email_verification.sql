-- Phase 2, email verification: when the person proved they own their email address. NULL until
-- they follow the link sent at registration (existing accounts included: nobody has yet).
ALTER TABLE users ADD COLUMN email_verified_at TIMESTAMPTZ;
