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
- A worker in auth-service's lifespan (and a background task right after the request) calls
  activity-service, then leaderboard-service, `DELETE /internal/users/{id}`
  (`X-Internal-Secret`), remembering each step that succeeded, retrying failures with a
  growing delay, and deleting the row when both are done. Same pattern as the award outbox.
  - Activity goes first: it deletes the person's `user_activities` and any award still in
    `award_outbox`, so no award of theirs can reach the leaderboard after the leaderboard has
    deleted them.
  - leaderboard-service deletes `user_scores`, `score_events` and `activity_daily_cheers` rows,
    replaces their id in `activity_daily_people` with one new random UUID per deleted account
    (stored nowhere else), leaves `activity_daily_totals` alone and clears the board cache.
  - Both are idempotent (204 also when there's nothing to delete).
- `ecorise_account_deletions_pending` / `_oldest_age_seconds` and the alert
  `AccountDeletionsStuck` (oldest over 1 h for 10 minutes) watch the outbox.

## Consequences
- The account is gone at once: login, refresh, `/users/me`, and activity-service (which checks
  every token with auth-service) stop working immediately. leaderboard-service verifies tokens
  locally, so an access token still works there until it expires (at most
  `ACCESS_TOKEN_EXPIRES_MIN`, 15 min); it then finds no score, but a cheer sent in that window
  would be stored under the old id. Accepted: short, and it names nobody.
- Counters stay true: the person still counts in "N people did this" on the days they did, and
  in every total, but nothing links those rows to them any more. Their cheers disappear from
  cheer counts.
- Small window with RabbitMQ: an award published just before activity-service deleted the
  submission may still be in the queue when the leaderboard deletes the person, and would then
  recreate a score row under the old id (and, since its event id is gone too, a replayed
  dead-letter would as well). The row would hold only points; calling leaderboard's internal
  delete again for that id removes it (`docs/known-issues.md` #10). Worth fixing if it is ever seen (a tombstone, or a delay
  before the leaderboard step).
- Every new table holding personal data must be covered by its service's export and
  `DELETE /internal/users/{id}` (noted in the services' `CLAUDE.md`).
- auth-service now needs `ACTIVITY_SERVICE_URL` and `LEADERBOARD_SERVICE_URL`, and the same
  `INTERNAL_SECRET` as the others; without them deletions wait in the outbox and the alert fires.
- Admin-authored provenance (`created_by` / `updated_by` on activities and users) is not
  personal data of the deleted person unless they were an admin; it is left as a bare id.
