# Known issues and tech debt

Last reviewed 2026-12-22. When you fix one, move it to "Fixed" in the same PR.

## Open

### 2. `activity_logs` table is unused
`app/models/activity_log.py` and the table exist, but no code writes to them.
Either wire it into the activity admin endpoints or drop it with a migration.

### 4. Dev credentials in `config.yml`
Fine for local use, but anything deployed must override them via env vars or SSM. This includes
`INTERNAL_SECRET` (`change-me` / `local-internal-secret`) and the super-admin bootstrap password.

### 5. Old JWT keys are in git history
The key files are no longer tracked (`make keys` generates them locally), but the old pairs
remain in history. Never reuse them; any deployed environment needs its own keys.

### 6. Existing RabbitMQ queues must be recreated once
`leaderboard_queue` is now declared with a dead-letter exchange. RabbitMQ refuses to redeclare
an existing queue with different arguments (`PRECONDITION_FAILED`), so on a broker that already
has the old queue, delete it once (management UI or `rabbitmqadmin delete queue name=leaderboard_queue`)
before starting the new community-service. Fresh brokers (`make deps-reset`, the stack) are fine.

### 7. "Today" is a UTC day
The shared counters (ADR 0005) group by UTC day, so for people far from UTC "today" starts and
ends at the wrong hour. Fix later by keeping a time zone per user (or per place) and grouping by it.

### 12. Audit `user_agent` is the gateway's, not the caller's
The gateway doesn't forward `User-Agent`, so auth-service records the gateway's httpx client
(`python-httpx/...`) in `audit_events.user_agent` for every request through it. Forward the
header (it isn't personal beyond what the audit log already keeps) or drop the column.

### 17. minikube overlay: the "never pull" patch misses the Deployments
`infra/k8s/overlays/minikube/kustomization.yaml` sets `imagePullPolicy: Never` on Deployments
selected by `app.kubernetes.io/component in (backend,gateway)`, but that label is only on the pod
templates, not on the Deployments themselves, so the patch matches nothing (only the Jobs get
`Never`). It works anyway because `:dev` tags default to `IfNotPresent`, but a missing image
would make minikube try a registry instead of failing fast. Fix: add the component label to the
Deployments' metadata (or patch by name).

### 18. Object storage is a single SeaweedFS node
Profile pictures (ADR 0009) are in one SeaweedFS container (`chrislusf/seaweedfs:4.59`, master,
volume, filer and S3 in one `weed server`) with one volume and no replication, in the stack and
on Kubernetes alike. Losing the volume loses the pictures (people can upload again; the URLs in
`users.avatar_url` then 404). Fine for now; for production use a managed S3 bucket (same
`AVATAR_*` settings) or a replicated SeaweedFS, and back the volume up meanwhile
(`docs/operations.md`). SeaweedFS's own anonymous access is per bucket, not per prefix; the
nginx in front of it (`infra/k8s/base/seaweedfs-s3-proxy.conf`) narrows anonymous requests to
GET/HEAD of `avatars/<id>/<uuid>.webp` without a query, but the bucket should still hold
nothing but pictures.

### 19. Profile picture uploads cost memory and CPU; the per-person limit is weaker without Redis
`PUT /users/me/avatar` decodes pictures in auth-service. Memory is bounded: JPEGs up to
`AVATAR_MAX_PIXELS` (16.8 MP) are decoded at 1/8 scale (about +2 MiB), PNG/WebP up to
`AVATAR_MAX_PIXELS_FULL_DECODE` (3072x3072) at full size (about +40 MiB), only on a dedicated
pool of `AVATAR_MAX_CONCURRENT` (2) threads, with `malloc_trim` after each and
`MALLOC_ARENA_MAX=2`; the rest wait up to 5 s and then get 503 `avatars_busy`. Measured with 40
parallel uploads: about +85 MiB at the peak, back to the baseline afterwards (ADR 0009). CPU is
not bounded the same way: each picture at the cap takes a few hundred ms.
The per-person limit (`AVATAR_UPLOAD_RATE_LIMIT`, 10 an hour) counts per
process while Redis is unavailable, and many accounts can still keep both slots busy. Fine at our
size; with real traffic, move decoding to a worker or a separate small service.

### 21. openapi.json marks `is_active` of `PATCH /v1/activities/{id}/activate` optional
activity-service requires `?is_active=true|false` (a 422 without it), but the spec lists the
parameter with `required: false`, saying so in its description: adding a required parameter to
an existing /v1 operation is a breaking change for oasdiff (`new-required-request-parameter`),
although it was always required. A generated client therefore lets the call compile without
it. Make it required in `/v2`, or with a CI exemption for this operation.

### 22. Optional request fields carry `default: null` in openapi.json
The docs-only request models (`services/api-gateway/app/api/schemas`) are pydantic models, so an
optional field gets `"default": null`. openapi-typescript's default `defaultNonNullable: true`
then types it as always present. Generate the client with `defaultNonNullable: false` (or strip
null defaults when building the spec).

### 23. openapi.json has no bearer security scheme
Routes that need a token show an optional `authorization` header parameter on every operation
instead of a `bearerAuth` scheme with per-operation `security`. Adding `security` to existing
operations is flagged by oasdiff (`api-security-anonymous-access-removed`); do it with a CI
exemption or in `/v2`, and drop the header parameter then (also a contract change).

### 24. openapi.json error codes and operation ids are not typed for clients
`ErrorDetail.code` is a free string, so an app switching on `daily_limit_reached` or
`idempotency_key_reused` compiles with a typo. And the `operationId`s are FastAPI's generated
ones (`log_activity_v1_activities_log_post`), which make ugly names in operation-based tooling
(`packages/api-client` works by path, so it isn't affected today). Fix: document the stable codes
as an enum (adding enum values to a response is not breaking) and set short `operation_id`s on
the gateway routes. Check whether renaming operation ids counts as breaking in oasdiff first.

### 27. `PATCH /admin/users/{id}/roles` takes a list but keeps only the first role
The body is `{"roles": [...]}` and `User.roles` stores only `roles[0]` (`["user", "org_admin"]`
becomes `user`), with no error; the list is also uncapped. Capping it (`maxItems`) or turning it
into one `role` is a breaking change to `/v1`: do it in `/v2`, or refuse more than one with 422
in auth-service and document it.

### 30. The mobile apps have no verified https app links yet
Emailed links (`{APP_URL}/reset-password?token=`, `/verify-email?token=`) are https links to the
web app. Opening them on a phone opens the browser, not the installed app: iOS Universal Links
(`associatedDomains` + `apple-app-site-association`) and Android App Links (`autoVerify` +
`assetlinks.json`) need the owner's production domain. Until then the web app handles them.
Emailed links must never use the app's custom scheme (`ecorise://`), which any app can claim.

### 32. The iOS Keychain refresh token can survive a reinstall
Keychain items outlive the app on iOS, so after deleting and reinstalling the app the stored
refresh token (`expo-secure-store`) may sign the person straight back in. Optionally clear it on
the first launch after install (a marker that isn't in the Keychain, e.g. a file in the app's
documents directory).

### 36. Activities saved before metadata schemas were checked may hold unsupported ones
Since `metadata_schema` is checked on create and update (`app/services/metadata_schema.py`),
logging skips whatever part of a stored schema it can't apply (a list `type`, a string
`minimum`) instead of failing with a 500, so those parts are simply not enforced. An existing
activity keeps such a schema until an admin saves a supported one. A one-off query over
`activities.metadata_schema` in each environment would find them.

### 37. The app copies activity-service's impact cap
The log form's impact preview (`apps/client/src/features/logForm.ts`) mirrors
`MAX_IMPACT_PER_LOG` from `services/activity-service/app/services/impact.py` and the impact
rules. A unit test reads impact.py and fails if the cap changes, but a change to the rules
themselves would make the preview drift until the app follows. Publishing the cap (or a preview
endpoint) would remove the copy.

### 38. Log form fields can't follow the schema's key order
`metadata_schema` is stored as JSONB, which doesn't keep object key order, so the API returns
`properties` in Postgres' order (shorter keys first). The app asks required fields first, then
the rest as received, and honours an optional `x-order` list of property names in the schema.
Storing the schema as `json` or documenting `x-order` for admins would make the order explicit.

### 39. The mobile app can't be opened offline
Logs made offline during a session wait in the offline queue (`apps/client/src/offline/`), but
opening the app without a connection shows "We can't reach EcoRise right now": restoring the
session needs `POST /v1/auth/refresh`, and the person's id (which the queue is tied to) comes
from `GET /v1/users/me`. Fix: when the refresh fails only because the device is offline, open
signed in with the last known profile (kept in the secure store) and refresh once back online.

### 40. A queue left by an expired session stays on the device until someone signs in
When a session expires (not a sign-out), the person's waiting logs stay on the phone,
encrypted, for when they sign in again; someone else signing in removes them unread. If nobody
signs in again they stay until the app is removed. A maximum age (e.g. 30 days) would bound it.

### 42. A same-task double-click on a settings option sends two saves
The units option's double-submit guard reads rendered mutation state, so two clicks delivered in
one browser task (a very fast double-click) both pass and send two identical PATCHes. Harmless
(the same value twice, idempotent); fix with a ref set synchronously in the handler.

### 43. Retired activities take up pages of Together's "What people did"
`GET /v1/community/activities` returns each retired activity as its own item (title null),
ranked by people like any other. The app folds them into one "no longer listed" line, but they
still fill the pages: on a stack with many retired activities (every e2e run retires one) a
listed activity with a couple of people can be several "Show more" taps down. Fix in the API:
leave retired activities out of the ranking (or return them as one total). The e2e pages with
Show more until it finds its row.

"Lately, together" (`GET /v1/community/recent`) has the same gap: community-service caps the
list at 20 groups before anyone knows which are listed, so many retired activities in one day can
still crowd out listed ones. The app asks for all 20 and hides the unlisted ones (unless every
one is); the real fix is in community-service.

### 44. Dead-lettered score events keep personal data with no limit

`leaderboard_queue.dead` keeps whole event bodies (user id, activity, points, impact, time).
Export and account deletion don't reach them and nothing expires them: they stay until someone
purges the queue by hand. Fix: a message TTL or a max length on the dead-letter queue (needs a
queue recreate, see #6) and a runbook step in `docs/operations.md`. Found by the data-ownership
map (`docs/architecture.md` §3.6).

### 45. No stated retention for app logs that carry user ids

Service logs carry `user_id` in their extra fields, and no retention period is set or documented.
Fix: decide a retention period (an owner call once there is a production log store) and document
it in `docs/operations.md`.

### 46. Activities saved before whole-tree validation may give fractional trees

Saving an activity now refuses a fractional fixed `trees` impact or `trees` per attribute (422),
but activities saved earlier were not checked, so the catalogue may hold one (`{"trees": 0.5}`,
`{"trees": {"per": ..., "amount": ...}}`). Logging one still works and stores a fractional tree
count, which the app shows rounded. Not migrated on purpose. Check:
`SELECT id, impact->'trees' FROM activities WHERE jsonb_typeof(impact->'trees') = 'object' OR
(jsonb_typeof(impact->'trees') = 'number' AND (impact->>'trees')::numeric % 1 <> 0);` and fix
any row with an admin `PUT`.

### 47. The award outbox retries a permanent failure forever

`award_outbox` retries every failed award with a capped backoff (`OUTBOX_RETRY_MAX_SECONDS`) and
never gives up: an award that can never be sent, for example one that doesn't fit
`activity.logged` v1 (`ValueError` from `message_bus.build_activity_logged`), stays in the table
with the reason in `last_error` and is retried every few minutes. Only the backlog gauges
(`ecorise_award_outbox_pending`, `..._oldest_age_seconds`) show it. Fix: mark a row permanently
failed on a `ValueError` or after N attempts, stop retrying it, and count it in a metric with an
alert and a runbook step in `docs/operations.md`.

### 48. A deleted admin's bare id stays in provenance columns

When an admin deletes their own account, their id stays in `users.created_by`/`updated_by`
(auth), `activities.created_by`/`updated_by` and `activity_logs.actor_id` (activity) and
`community_goals.created_by` (leaderboard). ADR 0007 allows it (a bare id, no account behind it),
but leaderboard's `deleted_users` tombstone holds the same id, so the rows stay linkable to "a
deleted account". Declared `keep` in each service's `PERSONAL_DATA_TABLES`. Fix direction (a
product call): replace the id with the nil uuid or a per-account stand-in on deletion. Found by
the personal-data conformance tests (ADR 0012).

### 49. A non-ASCII `X-Internal-Secret` is a 500 outside auth-service

`hmac.compare_digest` raises `TypeError` on a non-ASCII `str`, so such a header gives a 500 (and
an error log) instead of a 401 in `app/api/routes/internal.py` of activity-service and
community-service. Access is still refused. Fix as in auth-service's `app/internal/routes.py`:
compare bytes (`given.encode("latin-1")`, `expected.encode()`).

### 54. Two overlapping circles give away one person's daily number of logs

Someone in two circles with nearly the same people can subtract one circle's total from the other's
and get how many logs the person who is only in one made each day (community-service, ADR 0013, "Small
circles and differencing"). With a challenge for the same activity running in both, the subtraction also
gives which activity it was and its impact. They can create the second circle themselves, so on purpose. That person can't see it coming: they may not know the other circle
exists. Before `CIRCLES_ENABLED` is on for real users, the owner decides whether saying so in the
consent text is enough. Found in the security review of counting.

### 58. Clearing the display name in the app does nothing

The app sends `display_name: null` (`apps/client/src/features/MeSections.tsx`, `NameSection`), which
`PATCH /users/me` takes for "not changed"; only `""` clears it. The name comes back after a moment.
Fix: send `""`, or let an explicit null clear it.

### 61. Abandoned story counts can use up community-service's database connections

A count for `GET /v1/me/story` that takes over 10 seconds is given up: the request answers 503 and the
task is cancelled and forgotten (`services/community-service/app/story/service.py`, `_together`). On a
dead connection psycopg can hang even when cancelled, so the abandoned task may keep its connection. While
the database stays unreachable, each new count can leave one more behind until the pool is empty, and
then the service's other requests wait or fail too, possibly for a while after the database is back. Read
from the code, not reproduced. Fix ideas: a limit on abandoned counts, a small pool of their own, or
database timeouts (`statement_timeout`, TCP keepalives) that free a dead connection.

### 62. Old refresh tokens are never deleted
`refresh_tokens` gets a row per login and refresh, and nothing removes expired ones until the account is
deleted. There is also no index on `user_id`, which logout-all, password changes and account
deletion filter by. Fix: an index, and a periodic delete of rows some days past `expires_at`.

### 63. Logging an activity fails when activity-service's Redis is away
With `RATE_LIMIT_REDIS_URL` set, a dead Redis makes `POST` of a submission fail, and a hanging one holds the request
(`app/api/routes/submissions.py`: no fallback, no socket timeout). The one that hangs may still be saved
after the person got an error, so a retry without the same `Idempotency-Key` counts twice. Without Redis, the in-process limiter never forgets
its keys, so memory slowly grows. Fix: as in auth-service (`app/utils/rate_limiter.py`).

### 66. A session can be renewed for ever
A refresh-token family has no maximum age: someone who refreshes in time stays signed in until a
logout or a password change, a thief that reuse detection missed too (ADR 0008).

### 67. No login or forgot-password limit per account
Both limits count per IP and email together, so guesses from many addresses at one account aren't
limited. Fix: a second, higher limit per email alone, as verification emails have.

### 70. Shared milestones give everyone's exact totals without a floor

`GET /v1/me/milestones` returns `shared.next[].total`, everyone's all-time total per metric, to anyone signed
in, however few people are behind it. `/v1/community/impact` leaves such a metric out ([ADR 0016](adr/0016-amounts-need-three-people.md)),
so the milestones give it away. Fix idea: leave a metric out of `next` until three people contributed to it.

### 71. Counters per activity read the whole period on every request

`GET /v1/community/activities` and `/activities/{id}` count every activity of the period each time, also for one activity
or an id nobody knows: which amounts are hidden depends on all of them ([ADR 0016](adr/0016-amounts-need-three-people.md)).
They need no login and nothing is cached. With a million rows, `period=all` took 1.5 s; fine at beta size. Fix idea: keep the answer
without the viewer's part for a few seconds.

### 72. The goal card says "0 t CO₂ saved together" at the start of a big goal

Progress is shown in the target's unit (`goalWords` in `apps/client/src/features/CommunityGoal.tsx`), so 42 kg of a
10 t goal rounds to 0 t. A small community sees this for days. Fix: use the amount's own unit while it rounds to 0.

### 74. Registering tells whether an email has an account
`POST /auth/register` answers 409 for an email that has an account and 201 otherwise, and has no rate limit, so anyone
can test who is here. Fix: the same answer for both, with a mail to the owner of an existing account, and a limit per
address. Do it before the first invitation, with #67.

## Tech debt

- Each service duplicates `config_utils.py` and `logging_config.py` wrappers around `eco_common`.
- Pydantic class-based `Config` is deprecated (warnings in activity, leaderboard, gateway tests).
- SQLAlchemy is held below 2.1 in `eco_common`; upgrade all services together.
- `services/test.http` and the per-service `test.http` files call the services directly on their
  own ports, and `services/test.http` contains pasted (expired) tokens. Rewrite it against the
  gateway with request variables (`{{login.response.body.access_token}}`).
- `services/frontend` is a placeholder (the apps live in `apps/client`); `infra/` has no Terraform yet.

## Fixed

- **A stolen access token was enough to change the password** (was #65): `PATCH /users/me` now needs
  `current_password` with a new `password` (400 `current_password_required`, 403 `current_password_wrong`).
- **A login told whether an account exists** (was #64): by its time (no bcrypt for an unknown email), and by a 500
  instead of the 401 for a password with a NUL character. Both now get the same work and the same answer.
  Registering still tells (#74).
- **A new password with a NUL character was a 500** (was #73), and one with half a surrogate pair: bcrypt takes neither.
  Register, reset and `PATCH /users/me` now answer 400 `weak_password`.
- **auth-service had no rate limits without Redis** (was #8): with `REDIS_URL` unset, or Redis down or slow, the same
  limits now count in each process. What remains then: N replicas allow up to N times the limit, a
  restart forgets the counts, and a flood of 10,000 made-up identifiers per action can push out counters.
- **A stolen refresh token could outlive the real one** (was #15): tokens now belong to a family, one per
  login. Presenting a token again more than `REFRESH_REUSE_GRACE_SECONDS` after it was exchanged ends that login's
  session and is audited; logout ends the whole family too (ADR 0008).
- **Simultaneous refreshes with one token could all succeed, and a refresh or login in flight could survive a
  password change** (was #16): everything that issues or revokes refresh tokens now locks the person's row first.

- **The public community counters had no floor for small numbers** (was #60): `/v1/community/impact`, `/activities` and
  `/goal` gave exact amounts of one or two people. Amounts now need three people, and what is hidden can't be read as the total
  minus the rest; the number of people always shows. What it doesn't stop is in [ADR 0016](adr/0016-amounts-need-three-people.md).
- **The leaderboard failed if Redis went away after it was connected** (was #59): reading a board was a 500.
  With `REDIS_URL` set, an outage or a timeout (0.5 s) is now a miss, writes and clears are skipped, and nothing is
  kept in the process instead (replicas would disagree). After a missed clear, also that of an account
  deletion, Redis can serve the old board for up to `CACHE_TTL_SECONDS`.
- **The app's Log button was smaller than designed** (was #55): it used `h-14 w-14`, which isn't a
  step of our spacing scale, so Tailwind dropped both classes and the button shrank to its icon
  (about 38 px). It's a 56 px circle now, from a size token (`sizes.tabAction`), as the owner chose.
- **Starting a circle twice after a lost answer made two circles** (was #56): the app sends one
  `Idempotency-Key` until it knows that the circle started (`apps/client/src/features/startKey.ts`). Accepted: the key is
  in memory only, so after an app restart or page reload a retry can still start a second circle.
- **A web tab could carry on as another account with the first one's data on screen**: if someone else logged in in
  another tab and this one missed it, its next refresh took the new cookie. It now signs out here instead (`session.ts`).
- **Someone removed from a circle could hardly find where to report it** (was #57): My circles lists the
  circles they're no longer in and can still report, for 30 days (`GET /v1/circles/reportable`). Circles
  someone left aren't in it: we keep no record of who left (ADR 0013), so they report while leaving.
- **Sentry events and traces carried some ids** (was #52): log `extra`, raw paths, exception messages,
  log parameters and the URLs of internal calls. Events are now rebuilt from an allow-list
  (`eco_common/observability.py`; docs/operations.md, "Error tracking"). Sentry is still off everywhere.
- **Someone who left or was removed couldn't report the circle** (was #53): `POST /circles/{id}/leave`
  takes a `report`, and someone the owner removed can still report the circle for 30 days, even if the owner lifts the removal. Someone who
  left without reporting can't afterwards (ADR 0013).
- **`org_admin` could read everyone's submissions and emails** (`GET /activities/submissions`, `GET /admin/users`): both are `super_admin` only now; org scoping comes with Phase 5.
- **A log or favourite saved just as an account was deleted could stay** (was #11, #35): a
  request whose token check passed just before auth-service deleted the account, but which
  reached the per-person lock after activity-service's internal delete, was saved. The delete
  now writes a tombstone (`deleted_users`) under that lock; `POST /activities/log` and
  `PUT /activities/my/favourites` check it after taking the lock and refuse with the generic 401.
- **Backend services didn't log `X-Request-ID`** (was tech debt): auth, activity and
  leaderboard keep the gateway's id (same rule, else a new one), return it in the response,
  log it on every record (`request_id`, null outside a request) and forward it on their calls
  to other services (`eco_common.request_id`). `activity.logged` events carry it as
  `correlation_id` (kept in the award outbox).
  Still without the id: uvicorn's own `Exception in ASGI application` traceback after an
  unhandled error (Starlette re-raises it outside every middleware; the service's `Unhandled
  error` record just before it has the id).
- **Gateway calls sometimes failed on a connection the service just closed** (was #20): a
  pooled connection was reused just as uvicorn closed it after its 5 s keep-alive (503, "Server
  disconnected without sending a response"). Idle connections now expire after
  `UPSTREAM_KEEPALIVE_EXPIRY_SECONDS` (2 s), and a call is retried once, any method, on a
  `ConnectError` or on that disconnect on a reused connection. The 503 log has `error_type`.
- **auth-service logged raw emails** (was #14): login, bootstrap, SMTP and audit-failure logs
  carry the user id instead; a failed login for an unknown address logs `email_ref`, a 12-hex
  HMAC keyed with `INTERNAL_SECRET` (nothing without a secret). SMTP and audit failures log the
  error type, not the message or traceback (both quote the address). Every engine sets
  `hide_parameters=True`, so SQL errors and tracebacks never quote values.
- **`forgot-password` answered more slowly for real accounts** (was #28): both paths write one
  audit event and queue the same background task; the token and the email are made after the
  response (a no-op for an unknown address).
- **Reset tokens weren't checked against the current email** (was #29): `/auth/reset-password`
  compares the token's `email` claim to the account's under the row lock; after an email change
  the link gets the same generic 400 (audited as `email_changed`). No migration: the claim was
  already in the token.
- **Dev ports were published on every interface** (was #26): anyone on the same network could
  read MailHog (password reset links) or the RabbitMQ UI. Every published port in
  `docker-compose.yml` and `docker-compose.deps.yml` is now bound to 127.0.0.1, except the
  gateway (:8080, the documented entry point; `GATEWAY_PORT=127.0.0.1:8080` keeps it local).
- **CI actions were pinned by tag** (was #33): every `uses:` in `.github/workflows/` is now a
  full commit SHA with its `# vX.Y.Z` tag, and `.github/dependabot.yml` updates them weekly.

- **The Together feed didn't say whether you did it or cheered it** (#41): `GET /v1/community/activities`
  ignored the bearer token, so `others` and `cheered` were null even when signed in. It now
  takes the optional token like the one-activity endpoint.

- **"You and N others" depended on timing**: the `together` counters returned with a new log
  were read before the leaderboard had received that log (outbox, RabbitMQ), so they sometimes
  left it out. The gateway now adds the caller's own day for the activity (from activity-service,
  exact at once) to everyone else's counters (from leaderboard-service, the caller's events
  subtracted), and says so with `together.includes_this_log` (services/api-gateway/README.md).
- **A metadata schema with a list `type` made logging fail with a 500**: `"type": ["number",
  "null"]` reached the log-time validator. Unsupported schemas are now a 422 when an admin
  creates or updates the activity, and the validator skips what it can't apply (#36).
- **Log notes had no length cap**: `notes` is now at most 500 characters (422).

- **A disabled account could still refresh**: `POST /auth/refresh` checked `is_active` but not
  `disabled`, so a disabled person kept getting access tokens (leaderboard-service, which verifies
  locally, accepted them). It now checks both.
- **Database password in logs**: `eco_common.db` logged the full database URL (with the
  password) on every session, and an ERROR with a traceback for every ordinary HTTP error
  (a 401) raised inside a session. URLs are now logged with the password masked, and an
  `HTTPException` rolls back quietly (DEBUG).
- **leaderboard-service accepted any auth-service token** (refresh, reset, and the new email
  verification tokens) as a login. It now requires `type: access`.
- **Rate limiter logged raw emails** (login, forgot-password): identifiers are hashed in Redis
  keys and logs.

- **No daily cap on repeat submissions** (was #3): activities can set `daily_limit` and
  `cooldown_seconds` (PR #11).

On `feature/monitoring`:
- **Nothing alerted on the leaderboard dead-letter queue.** leaderboard-service now reports the
  queue's depth as a metric, and `ScoreEventsDeadLettered` pages when it's above 0 for a minute
  (`monitoring/prometheus/alerts.yml`; runbook in `docs/operations.md`).

On `fix/no-lost-activities`:
- **Awards could be lost between activity and leaderboard.** activity-service sent each award
  once, after the submission was saved; if RabbitMQ or the leaderboard was down, the failure
  was logged and the points never arrived. Awards now go through a transactional outbox
  (`award_outbox`, written with the submission), sent right away and retried by a worker until
  delivered. RabbitMQ publishes are `mandatory` on a channel with `on_return_raises`: before,
  the broker confirmed and then dropped a message no queue was bound to receive (e.g. before
  the leaderboard had declared its queue). Awards lost before this change can't be recovered
  automatically.
- **The leaderboard consumer stopped for good** if RabbitMQ refused its first connection, while
  the service kept reporting healthy. It now retries with a growing delay, and `/health`
  reports `consumer`: `connecting`, `consuming`, `reconnecting` or `disabled`. The Kubernetes
  init container that worked around it is gone.
- **Deleting an activity that people had logged failed with 500.** It now returns `409`:
  deleting would erase people's history, so a logged activity can only be deactivated.
- **Activities accepted negative points.** The API rejects them (`422`), and a database check
  enforces it (existing negative values were set to 0).

On `feature/gateway-improvements`:
- **The gateway exposed only 6 endpoints**: the leaderboards, password reset, profile, activity
  details, a user's own submissions and every admin route were unreachable through it. It now
  covers them all, except internal ones.
- **Backend services saw every user as the gateway**: auth's rate limits and audit log recorded
  the gateway's address for everyone. The gateway now sends the caller's address
  (`X-Forwarded-For`) and the services trust it.
- **Gateway dropped `Retry-After`** on 429 responses, and the register/login routes rejected
  any body field that wasn't a string.
- **A new HTTP connection per request** to each service; now pooled.
- **`/me/summary` called the services one after another** and failed completely if one was
  down; now concurrent, with stats and rank optional.
- **nginx returned 404 for every `/api/...` request** (the prefix wasn't stripped), and its
  `/services/...` routes exposed the backend services, including `/internal/...`, to the
  public. Now `/api/` reaches the gateway and nothing else is routed.
- No request ids, readiness check or CORS support in the gateway; all added.

On `feature/flyway-and-db-fixes` (PR #3):
- **Migrations moved to Flyway** with a drift test, Postgres-based tests and a migrations CI job
  ([ADR 0003](adr/0003-adopt-flyway.md)).
- **auth-service was broken on Postgres**: the migrations created `users.roles` but the model
  maps `role`, and the enum stored names (`SUPER_ADMIN`) against a type with lowercase values.
  Register and login returned 500. Fixed by `V2__rename_users_roles_to_role.sql` and the model.
- **Schema drift in every service** (JSON vs JSONB, nullability, missing and extra indexes,
  naive timestamps). All columns are now `timestamptz` (UTC) and the drift test enforces the rest.
- **HTTP award path** posted to the wrong URL, without `X-Internal-Secret`, and rejected the 201.
- **Lost leaderboard updates**: totals were read, changed in Python and written back, so concurrent
  awards overwrote each other (20 concurrent awards gave 2 instead of 21 in a test). Now a single
  `INSERT ... ON CONFLICT DO UPDATE`.
- **Duplicate awards**: a redelivered RabbitMQ message or retried HTTP call added the points again.
  Events now carry `event_id` and are recorded once in `score_events`.
- **Monthly leaderboard never reset**: monthly points accumulated forever. `user_scores.monthly_period`
  restarts them each month, and the monthly board only shows the current month.
- **Consumer lost or looped on bad messages**: malformed messages were requeued forever, and a crash
  in the consumer task went unnoticed. Now one retry, then the dead-letter queue, and exits are logged.
- **`formula` scoring used `eval`**: replaced by a whitelisting AST evaluator (`safe_expression.py`);
  formulas are validated when the activity is saved. Booleans no longer count as numbers.
- **Submission rate limit ignored its settings**: the route imported the limiter before startup
  configured it, so every user was held to the 1-per-minute default. The Redis limiter also allowed
  only `limit - 1` hits.
- **Gateway double-wrapped errors** (`{"detail": "{\"detail\": ...}"}`) and leaked internal URLs.
- **Root `docker-compose.yml` couldn't run**: now one shared `services/Dockerfile` and a working stack.
- **Port mismatches** in `config.yml` (auth `APP_PORT`, activity's leaderboard URL).
- **Raw email addresses in logs** from `notify.py`.
- **Deprecated `@app.on_event`** replaced with `lifespan` in auth, activity and leaderboard.
- **Stale files** removed: `auth-service/manage.py`, `auth-service/init.sql`, the activity-only
  Dockerfile and compose file, and the unused gateway key pair.

On `chore/repo-organization` (PR #2):
- CI workflows were under `services/.github/` and never ran; Poetry 1.8.3 couldn't read the lock
  files; `--no-root` installs couldn't import `app`; `SettingsManager` ignored `CONFIG_FILE`;
  `eco_common` didn't declare its dependencies; lint failures; flaky leaderboard tests from
  untracked `asyncio.create_task`.

On `fix/reset-once-last-super-admin`:
- **Password reset links worked more than once** (was #9): a reset token carries `pwv`, a
  fingerprint of the password hash it was issued for, checked under a row lock, so a link works
  once and every open link stops working when the password changes. Links sent before the fix
  are refused (people ask for a new one).
- **The last super admin could be deleted or demoted** (was #10): `DELETE /users/me` and
  `PATCH /admin/users/{id}/roles` answer 409 `last_super_admin` when no other active super admin
  would remain, race-safe (the super admins' rows are locked before counting).
- **A password reset or change didn't end other sessions** (was #25): `/auth/reset-password` and
  a password change through `PATCH /users/me` revoke every refresh token of the account in the
  same transaction, under the user row lock. Access tokens stay valid until they expire.
- **`/auth/reset-password` answered 401 for a deleted account** and 400 for every other bad
  token; it's the same 400 now.

On `feature/app-backend-gaps`:
- **Passwords longer than 72 bytes were cut silently, and over 4096 bytes a 502** (was #34):
  bcrypt uses 72 bytes and passlib raised `PasswordSizeError` past 4096. New passwords over 72
  UTF-8 bytes are 400 `weak_password` (published as `max_bytes` in `GET /auth/password-policy`),
  and no password value over 1024 characters reaches passlib (login: the generic 401).
  Passwords set before keep working.

On `feature/app-logging`:
- **Together made one request per activity row** (was #31): `/v1/community/activities` items
  now carry `title` and `category` (`feature/app-backend-gaps`), and the app shows them
  directly, without a `GET /v1/activities/{id}` per row.

On `fix/sentry-no-local-variables`:
- **Sentry events could carry secrets and personal data in local variables** (was #50): events
  held the local variables of every stack frame, for unhandled errors and for handled 5xx answers
  (a deliberate 503) alike. That could have sent `INTERNAL_SECRET` (request headers, the settings
  object), the database password (`DATABASE_URL`), ids, names and emails. Now
  `include_local_variables=False`. Traces (off by default) skipped the scrubbing and held the
  request's headers, body and query string; they are scrubbed too, and the query strings of
  outgoing calls (user ids) are dropped from both. No checked-in config has ever set `SENTRY_DSN`.

On `feature/body-size-limit`:
- **No service limited the size of a request body** (was #51): any size was read into memory before
  being refused. Every service now refuses a body over `MAX_BODY_BYTES` (1 MiB) with 413
  `body_too_large`, by its declared length before reading it, or as soon as the bytes received pass
  the limit (`eco_common.body_limit`). Profile picture uploads keep their own, larger limits.
