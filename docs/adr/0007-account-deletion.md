# 0007. Delete an account in auth-service at once, and everywhere else through an outbox

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
Phase 2 (`docs/roadmap.md`): people must be able to delete their account in the app (Apple
requires it) and download their data (GDPR requires both). A person's data is spread over
three databases: the account and audit events in auth-service, every log in activity-service,
and scores, score events, the days they were counted on and their cheers in
leaderboard-service. Services don't read each other's tables, so auth-service can't delete the
rest itself, and one HTTP call per service during the request could leave data behind if a
service is down.

The shared counters are the product ("214 people biked today"). Deleting a person's rows from
`activity_daily_people` would make history change ("yesterday 214, now 213"); keeping their id
there would keep a link to them.

## Decision
- **Export:** each service serves its own `GET .../me/export` (bearer token, own data only); the
  gateway's `GET /v1/me/export` calls all three and returns one JSON file
  (`{exported_at, profile, activities, community}`, `Content-Disposition: attachment`). It is
  complete or nothing: any failure is `503 export_unavailable`, never a partial export.
- **Deletion:** `DELETE /v1/users/me` with `{"password"}` (re-confirmed; wrong is the generic 401).
  In one transaction auth-service deletes the user row (refresh tokens cascade), clears
  `principal_id`, `principal_email`, `ip_address` and `user_agent` on their audit events (kept,
  so security history stays countable), and adds a row to the `account_deletions` outbox. 202.
  (The export lists only audit events recorded with the person's id: events recorded for the
  email address alone may come from before the account existed, i.e. someone else's IP.)
- A worker in auth-service's lifespan (and a background task right after the request) calls
  activity-service, then leaderboard-service, `DELETE /internal/users/{id}`
  (`X-Internal-Secret`), remembering each step that succeeded, retrying failures with a
  growing delay (capped, so it can't overflow), and deleting the row when both are done. Same
  pattern as the award outbox; rows are claimed and committed one at a time, so a row is
  locked only during its own calls and one row's failure can't undo another's progress.
  - Activity goes first: it deletes the person's `user_activities` and any award still in
    `award_outbox`, so no award of theirs can reach the leaderboard after the leaderboard has
    deleted them. It also writes its own tombstone, `deleted_users (user_id, deleted_at)`,
    under the per-person lock its logs and favourites take: a log or favourites change whose
    token check passed just before the account went, and which reaches the lock after the
    deletion, gets the generic 401 and writes nothing (known issues #11, #35).
  - leaderboard-service deletes their `user_scores` and `activity_daily_cheers` rows, replaces
    their id in `score_events`, `activity_daily_people` and the entries of
    `leaderboard_snapshots` with one new random UUID per deleted account (stored nowhere else),
    leaves `activity_daily_totals` alone and clears the board cache. `score_events` rows are
    kept (unlinked) so their event ids still turn a redelivered award into a no-op.
  - leaderboard-service also writes a tombstone, `deleted_users (user_id, deleted_at)`. Every
    later score event for that id is ignored like a duplicate (HTTP 200 `applied: false`; the
    consumer acks and drops it): no score, no counters. Cheering (`POST`/`DELETE`) with a
    deleted id is the generic 401. Writes for one person (score events, cheers, deletion) take a
    per-person advisory lock, so an award applied concurrently with the deletion either finishes
    first (and is unlinked) or sees the tombstone. The tombstone holds only the bare id, which no
    longer refers to an account anywhere.
  - Both are idempotent (204 also when there's nothing to delete).
  - Profile pictures (added with [ADR 0009](0009-profile-pictures.md)): a third step deletes
    every object under `avatars/<user_id>/` in object storage (`avatar_done_at`), independently
    of the other two (no order needed), retried like them until storage confirms. A person with
    no picture while storage isn't configured gets it marked done at once. The export includes
    `avatar_url` and `settings`.
- `ecorise_account_deletions_pending` / `_oldest_age_seconds` and the alert
  `AccountDeletionsStuck` (oldest over 1 h for 10 minutes) watch the outbox.

## Consequences
- The account is gone at once: login, refresh, `/users/me`, and activity-service (which checks
  every token with auth-service) stop working immediately. leaderboard-service verifies tokens
  locally, so an access token still works there until it expires (at most
  `ACCESS_TOKEN_EXPIRES_MIN`, 15 min), but only for reads, which find nothing: its cheers are
  refused and its score events ignored.
- Counters stay true: the person still counts in "N people did this" on the days they did, and
  in every total, but nothing links those rows to them any more. Their cheers disappear from
  cheer counts. A late, redelivered or replayed award for them changes nothing.
- Every new table holding personal data must be covered by its service's export and
  `DELETE /internal/users/{id}` (noted in the services' `CLAUDE.md`).
- auth-service now needs `ACTIVITY_SERVICE_URL` and `LEADERBOARD_SERVICE_URL`, and the same
  `INTERNAL_SECRET` as the others; without them deletions wait in the outbox and the alert fires.

What is left behind, and why:
- `created_by` / `updated_by` on activities and users: admin provenance, a bare id; personal data
  of the deleted person only if they were an admin.
- `community_goals.created_by` (leaderboard-service): the super admin who set a community goal;
  the same kind of admin provenance, a bare id.
- `activity_logs.actor_id`: the reviewer of a submission; the table is unused (known issue #2).
- Nothing from an upload racing the deletion: an upload stores its object while holding the
  person's row lock (ADR 0009), so the deletion's `DELETE` waits for it and the avatar step then
  sweeps the prefix, or the upload finds the row gone and stores nothing. An object stored just
  before a failed commit stays under the person's prefix and is swept by their next upload,
  removal, or the deletion's avatar step.
- Copies of a public person's picture in browsers' and CDNs' caches (the URL itself stops
  working once the object is deleted).
- auth-service's rate-limit keys in Redis: hashed identifiers, expire with their window.
- leaderboard-service's in-process name cache (`profiles.py`): expires within
  `PROFILE_CACHE_SECONDS` (30 s); auth-service stops returning the person at once.
- Old access tokens: valid until they expire (above); after the tombstone they can only read.
- The tombstones (`deleted_users` in leaderboard- and activity-service): the bare id, needed to
  refuse late events, logs and favourites.
