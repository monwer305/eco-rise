# EcoRise Architecture & System Overview

> Moved from `services/SYSTEM_REPORT.md`. Paths below are relative to `services/`. Keep this file current when architecture or cross-service contracts change. Known defects are tracked in [known-issues.md](known-issues.md).

## 1. Platform Summary
- **Architecture**: Distributed microservices built with FastAPI 0.110, Python 3.13, and shared `eco_common` utilities. Services communicate via HTTP and share conventions for configuration, logging, and database access.
- **Services in scope**:
  - `auth-service`: Identity provider issuing RS256-signed JWTs, managing user lifecycle, and enforcing role-based access.
  - `activity-service`: Catalogues environmental activities, lets users log completions, and pushes point awards toward the leaderboard domain.
  - `community-service`: Aggregates point totals, ranks users, caches top results, and exposes leaderboard views.
    Formerly `leaderboard-service`; renamed because it also holds the shared counters, goals and cheers, and next circles ([ADR 0013](adr/0013-circles-and-shared-challenges.md)). Its database, queue, metrics and `LEADERBOARD_SERVICE_URL` keep the old name.
  - `api-gateway`: The single public entry point; passes requests through to the three services and aggregates `/me/summary`.
  - `nginx` (optional): edge proxy in front of the gateway only.
- **Shared library**: `common/eco_common` bundles logging, configuration, database pooling, enums, and rate-limiting primitives for reuse.

## 2. Tech Stack
| Layer | Details |
| --- | --- |
| Language | Python 3.13 |
| Framework | FastAPI (web), Pydantic v2 (schemas), Starlette (ASGI) |
| Web Server | Uvicorn (`uvicorn[standard]`) |
| Database | PostgreSQL 15, one database per service; tests run on Postgres too |
| ORM / Migrations | SQLAlchemy 2.0 (sync in auth, async elsewhere); Flyway SQL migrations per service ([ADR 0003](adr/0003-adopt-flyway.md)) |
| Auth / Security | RS256 JWT (private/public key pair), bcrypt password hashing, JWT key rotation via JWKS |
| HTTP Clients | `httpx` (sync/async) for inter-service calls |
| Object storage | S3-compatible (SeaweedFS's S3 gateway locally and on the cluster) for profile pictures, via boto3; images re-encoded with Pillow ([ADR 0009](adr/0009-profile-pictures.md)) |
| Rate Limiting | Sliding-window limiter with optional Redis backend (`redis>=5`). In-memory fallback for local/dev |
| Configuration | YAML driven via `eco_common.config.SettingsManager`; overrides through env vars or AWS SSM Parameter Store |
| Logging | Structured logging with console/JSON formatters, sensitive field redaction, consistent logger acquisition via `eco_common.logging` |
| Testing | `pytest`, `pytest-asyncio`, FastAPI `TestClient` |
| Packaging | Poetry for dependency management (`pyproject.toml` per service) |

## 3. Service Capabilities
### 3.1 Auth Service (`services/auth-service`)
**Purpose**: Central identity provider issuing access/refresh tokens, enforcing password policy, tracking audit events, and exposing JWKS for downstream verification.

**Key Features**
- Registration, login, refresh, forgot-password, reset-password flows with generic error messaging.
- Role management (`user`, `org_admin`, `super_admin`), including admin endpoints for listing and updating users.
- RS256 JWT signing, JWKS endpoint at `/.well-known/jwks.json`.
- Rate limiting for login, forgot-password and verification emails, shared through Redis; per process without it.
- Email verification: a link at registration, `users.email_verified_at`; login can require it (`REQUIRE_VERIFIED_EMAIL`).
- Token types (claim `type`): `access`, `refresh`, `reset`, `verify_email`, all signed with the same key. Only `access` authenticates a request: auth-service and community-service both check it. Reset and verification tokens travel in email links.
- Password policy enforcement, bcrypt hashing, configurable token lifetimes.
- Audit trail (`audit_events`) for failed logins, password resets and changes, and refresh-token reuse.
- Internal provenance tracking via `created_by` / `updated_by` columns on `users`.
- Data export and account deletion ([ADR 0007](adr/0007-account-deletion.md)): `GET /users/me/export`
  (profile and the person's own audit events); `DELETE /users/me` (password again) deletes the account
  at once, anonymises their audit events, and queues the deletion of their data in activity- and
  community-service in the `account_deletions` outbox, which a worker in the lifespan works off.
- Settings and profile picture ([ADR 0009](adr/0009-profile-pictures.md)): `users.settings` (units,
  time zone, language, notifications; preferences only for now), and `users.avatar_url`, a
  re-encoded 256x256 WebP in object storage at `avatars/<user_id>/<uuid>.webp`, publicly readable
  but unguessable. Others see name and picture only for public people.

**Major Endpoints**
| Method | Path | Purpose | Auth |
| --- | --- | --- | --- |
| POST | `/auth/register` | Create standard user | Public |
| POST | `/auth/login` | Issue access + refresh tokens | Public |
| POST | `/auth/refresh` | Rotate refresh token | Public (refresh token) |
| POST | `/auth/logout` | Revoke that refresh token (204 for any token) | Public (refresh token) |
| POST | `/auth/logout-all` | Revoke all of the caller's refresh tokens | Bearer |
| POST | `/auth/forgot-password` | Initiate reset email (generic success) | Public |
| POST | `/auth/reset-password` | Set new password via token | Public |
| POST | `/auth/verify-email` | Confirm the email address | Public (verification token) |
| POST | `/auth/verify-email/resend` | Send the link again (generic response) | Public |
| GET | `/auth/verify` | Resolve current user from access token | Bearer |
| GET | `/users/me` | Fetch profile | Bearer |
| PATCH | `/users/me` | Update display name, visibility, password (needs `current_password`) | Bearer |
| DELETE | `/users/me` | Delete the account (`{password}`), 202 | Bearer |
| GET | `/users/me/export` | Profile, settings, picture URL and own audit events (data export) | Bearer |
| GET, PATCH | `/users/me/settings` | App settings (PATCH merges) | Bearer |
| PUT, DELETE | `/users/me/avatar` | Set (multipart `file`) or remove the profile picture | Bearer |
| GET | `/admin/users` | List users (pagination/filter) | `super_admin` |
| PATCH | `/admin/users/{id}/roles` | Replace user roles | `super_admin` |
| GET | `/.well-known/jwks.json` | JWKS for downstream verifiers | Public |
| GET | `/health`, `/health/ready` | Liveness; readiness (checks the database, 503 when it doesn't answer). `/status` is a deprecated alias of `/health` | Public |

**Persistence**
- `users` table (UUID PK, hashed credentials, role enum, audit fields, `settings` JSONB, `avatar_url`).
- Object storage bucket `AVATAR_BUCKET` (`avatars/<user_id>/...`): profile pictures only, written by
  auth-service alone with a bucket-only key; anonymous reads of objects by key, no listing (SeaweedFS S3 identities, and an nginx in front that is the only open port and lets anonymous requests only GET/HEAD a picture).
- `refresh_tokens` (hashed tokens, rotated on use; `family_id` groups those of one login).
- `audit_events` (audit log; a deleted person's events stay with id, email, IP and user agent cleared).
- `account_deletions` (outbox: deleted accounts whose data other services, and object storage, still have to delete).
- Flyway migrations in `auth-service/db/migrations/`.

**Integration Points**
- Optional Redis (`REDIS_URL`) to share rate limits between replicas; else each process counts by itself.
- Optional AWS SSM Parameter Store for secure configuration overrides.
- SMTP credentials required externally for real password reset emails.
- Account deletion: calls activity-service, then community-service, `DELETE /internal/users/{id}`
  (`X-Internal-Secret`) until both answer 2xx (`ACTIVITY_SERVICE_URL`, `LEADERBOARD_SERVICE_URL`),
  and deletes the person's pictures from object storage (independently of those two).
- Object storage (`AVATAR_*`): S3 API at `AVATAR_STORAGE_ENDPOINT_URL`; browsers load pictures
  from `AVATAR_PUBLIC_BASE_URL` directly, never through the gateway.
- `/internal/users/profiles` returns `display_name` and `avatar_url` of public people for
  leaderboard entries.
- `/internal/users/names` returns names of active people whatever their visibility, only for
  people who share a circle ([ADR 0013](adr/0013-circles-and-shared-challenges.md)). Leaderboards
  must keep using `/internal/users/profiles`.

### 3.2 Activity Service (`services/activity-service`)
**Purpose**: Activity catalogue and logging API. Admins curate activities; end users log completions to earn points. Awards reported to leaderboard client asynchronously.

**Key Features**
- Activity CRUD operations with admin role checks (uses Auth Service tokens).
- User activity logging (repeat submissions allowed, limited per user per minute), optional proof URLs, auto-approved submissions.
- Background task to call community-service upon log creation (gracefully handles remote failures).
- Pagination/filtering for admin review endpoint (`/activities/submissions`).
- Submission stats (`total_points`, `total_logs`, `impact`) per user.
- Real-world impact per activity (`activities.impact`), computed for each submission when it's logged ([ADR 0005](adr/0005-shared-impact-counters.md)).
- Optional countable noun per activity (`activities.noun`, `{one, many}`, `eco_common.nouns`), so apps can say "38 of 100 bike rides".
- Redis-enabled rate limiter (configurable, default in-process).
- Provenance tracking on activities (`created_by`, `updated_by`).

**Major Endpoints**
| Method | Path | Purpose | Auth |
| --- | --- | --- | --- |
| GET | `/activities/` | List active catalogue entries | Public |
| GET | `/activities/{id}` | Activity detail | Public |
| POST | `/activities/` | Create activity | Admin |
| PUT | `/activities/{id}` | Update activity | Admin |
| PATCH | `/activities/{id}/activate` | Toggle active flag | Admin |
| DELETE | `/activities/{id}` | Remove activity | Admin |
| POST | `/activities/log` | Log activity completion | User JWT |
| GET | `/activities/my` | User’s activity logs | User JWT |
| GET | `/activities/my/stats` | Aggregate stats (points/logs) | User JWT |
| GET | `/activities/my/milestones` | What their logs reached (logs, weeks, impact) and when ([ADR 0014](adr/0014-milestones-derived-on-read.md)) | User JWT |
| GET | `/activities/my/export` | Every log of theirs, all fields, plus stats (not paginated) | User JWT |
| DELETE | `/internal/users/{id}` | Delete a deleted account's logs, favourites and unsent awards; tombstone the id so later logs and favourites are refused (idempotent) | Internal secret |
| GET | `/activities/submissions` | Admin review (limit/offset/user/activity filters) | `super_admin` |
| GET | `/health` | Liveness check | Public |

**Persistence**
- `activities` (UUID PK, metadata, created/updated by).
- `user_activities` (UUID PK, earned points, proof/notes, indexes for review). The same activity can be logged repeatedly.
- `activity_logs` (admin audit trail; table exists, not written yet).
- Flyway migrations in `activity-service/db/migrations/`.

**Integration Points**
- Depends on Auth Service (`AUTH_SERVICE_URL`) for token verification.
- Saves each award in `award_outbox` in the same transaction as the submission (transactional outbox), then sends it with `event_id` = submission id right after the response and from a worker until delivered: publishes `activity.logged` v1 (event envelope, ADR 0010; the legacy flat fields kept for one release) to RabbitMQ (persistent, `mandatory`, publisher confirms) when `RABBITMQ_URL` is set, otherwise calls `POST /internal/leaderboard/update` with `X-Internal-Secret`. Delivery is at-least-once; the leaderboard's `score_events` makes repeats no-ops. Every submission is sent, 0 points included; the event carries `activity_id` and `impact` for the shared counters.
- `formula` scoring rules are evaluated by a whitelisting AST evaluator (`app/services/safe_expression.py`), validated when the activity is saved.
- Submission rate limit counted in Redis (`RATE_LIMIT_REDIS_URL`) while it answers, else in each process (an outage can give
  someone a second allowance); its 429 has `Retry-After`.

### 3.3 Community Service (`services/community-service`)
**Purpose**: Aggregate global and monthly point totals, expose leaderboard endpoints, and accept point increments from the Activity Service.

**Key Features**
- Tracks cumulative + monthly scores per user in PostgreSQL.
- Provides global/monthly leaderboard APIs with pagination.
- Exposes `/leaderboard/me` for per-user rank lookup.
- Internal service endpoint increments scores and triggers async cache refresh.
- Optional Redis cache holding top-N results; snapshots persisted for auditing.

**Major Endpoints**
| Method | Path | Purpose | Auth |
| --- | --- | --- | --- |
| GET | `/health` | Liveness probe | Public |
| GET | `/leaderboard/global` | Global leaderboard (total points) | Public |
| GET | `/leaderboard/monthly` | Monthly leaderboard | Public |
| GET | `/leaderboard/me` | Current user rank/statistics | Bearer |
| GET | `/leaderboard/me/export` | Their score, score events, days counted, cheers, circles (data export) | Bearer |
| GET | `/community/me/cheers` | Cheers their logs received, per day and activity (counts only) | Bearer |
| GET | `/community/me/milestones` | What everyone reached together and when, whether the caller was part of it, and what is next ([ADR 0014](adr/0014-milestones-derived-on-read.md)) | Bearer |
| GET | `/community/me/story` | The last full week: what everyone did together (numbers of 10 people or more only), shared milestones, the caller's part ([ADR 0015](adr/0015-weekly-story.md)) | Bearer |
| POST, GET | `/circles`, `/circles/{id}` | Create a circle (retries are safe with an `Idempotency-Key`); the caller's circles; one with its logs this week and last and its last two challenges (`CIRCLES_ENABLED`, off by default) | Bearer |
| GET | `/circles/reportable` | Circles the caller was removed from in the last 30 days and can still report | Bearer |
| PATCH, DELETE | `/circles/{id}` | The owner renames or closes it | Bearer |
| GET | `/circles/{id}/members` | Members' names (null without auth-service), roles and member references | Bearer |
| POST | `/circles/{id}/leave` | Leave; an owner names a successor; optionally report the circle or a member | Bearer |
| DELETE | `/circles/{id}/members/{member_id}` | The owner removes a member, who can't rejoin | Bearer |
| GET, DELETE | `/circles/{id}/removals[/{removal_id}]` | The owner's list of removed people; lift one | Bearer |
| POST | `/circles/{id}/members/{member_id}/block` | Hide each other's names, everywhere | Bearer |
| PUT | `/circles/{id}/pair-totals` | In a circle of two: agree to show its numbers, or withdraw | Bearer |
| POST | `/circles/{id}/reports` | Report the circle or a member to the operators; for 30 days also someone removed, the circle only | Bearer |
| GET, DELETE | `/blocks[/{id}]` | The caller's blocks; take one back | Bearer |
| POST, DELETE | `/circles/{id}/challenges[/{challenge_id}]` | The owner starts a shared challenge at the circle's next midnight; calls it off | Bearer |
| PUT, DELETE | `/circles/{id}/invite` | The owner's invite code: replace, end | Bearer |
| POST | `/circles/invites/preview`, `/circles/join` | See whose circle a code opens; join it (10 tries a minute per person) | Bearer |
| POST | `/internal/leaderboard/update` | Increment score (Activity → Leaderboard) | Internal secret |
| DELETE | `/internal/users/{id}` | Delete a deleted account's score and cheers; unlink their score events, counted days and snapshot entries; take them out of their circles; tombstone the id so later events are ignored | Internal secret |
| GET, POST | `/admin/circles/reports[/{id}/handled]` | Reports about circles, open ones first; mark one handled (clears both person ids). This and the next also work with `CIRCLES_ENABLED` off | `super_admin` |
| DELETE | `/admin/circles/{id}` | Close any circle | `super_admin` |
| POST | `/admin/leaderboard/recalculate` | Rebuild cache/snapshots | `super_admin` |

**Persistence**
- `score_events`: one row per applied award, keyed by `event_id`, with its `activity_id` and `impact`. Replays are no-ops ([ADR 0004](adr/0004-idempotent-score-ledger.md)).
- `circle_week_totals`: logs per circle, week and day counted, from new events with a `done_at` ([ADR 0013](adr/0013-circles-and-shared-challenges.md)).
- `circle_challenges` / `circle_challenge_totals`: a circle's shared challenges (with the activity's title and noun as they were at creation), and logs and impact per challenge and day counted, added with the week's. Neither says who set one or whose logs they are.
- `activity_daily_totals` / `activity_daily_people`: the shared "together" counters (logs, impact and people per activity per UTC day), updated in the same transaction as a new event ([ADR 0005](adr/0005-shared-impact-counters.md)). Read through the public `/community/impact` and `/community/activities[/{id}]` (`period` = today, week, month, all), which show amounts only from three people on (`amounts_shown`, [ADR 0016](adr/0016-amounts-need-three-people.md)). With a token, `/community/activities/{id}` also gives everyone-but-the-caller (`others`, `others_logs`, `others_impact`: counters minus the caller's own `score_events`, in one statement); the gateway adds the caller's own day from activity-service to make a new log's `together` exact at once (services/api-gateway/README.md).
- `activity_daily_cheers`: one row per person cheering an activity on a day; counted as `cheers` in those views (`POST`/`DELETE /community/activities/{id}/cheers`). Joined with `activity_daily_people` it also gives the cheers a person received (`GET /community/me/cheers`, gateway `/v1/me/cheers`): counts per day and activity they logged, never who cheered; nothing extra is stored.
- `deleted_users`: tombstones of deleted accounts (bare id); their score events are ignored and they can't cheer ([ADR 0007](adr/0007-account-deletion.md)).
- `user_scores` (user id PK, total points, `monthly_points` for `monthly_period`, timestamps). Updated with one atomic upsert per event; the monthly count restarts each month.
- `leaderboard_snapshots` (JSONB snapshots of top-N data, written by the admin recalculate endpoint).
- `circles` / `circle_members`: small private groups ([ADR 0013](adr/0013-circles-and-shared-challenges.md)), touched only by the module `app/circles/`. Changes lock the person, then the circle rows in id order.
- Flyway migrations in `community-service/db/migrations/`.

**Integration Points**
- Validates bearer tokens using Auth service public key (`AUTH_PUBLIC_KEY_PATH`).
- Privacy: asks auth-service `GET /internal/users/profiles` which people on a board page are public (cached 30 s); only they get a `user_id`, `display_name` and `avatar_url` ([ADR 0009](adr/0009-profile-pictures.md)), everyone else is `anonymous` (all three null). If auth-service can't answer, everyone is shown anonymously ([ADR 0006](adr/0006-privacy-visibility.md)).
- Circles: asks auth-service `POST /internal/users/names` for names of people who share a circle, whatever their visibility (own client and 30 s cache, `app/circles/names.py`; never used by leaderboards). Without an answer, creating, previewing and joining are a 503. The preview shows the owner's name to someone holding a live code: the one lookup for a person who isn't a member yet.
- Challenges: asks activity-service `GET /activities/{id}` once, when one is created, before any lock (`ACTIVITY_SERVICE_URL`, 2 s; `app/circles/activities.py`); without an answer that is a 503.
- Consumes score updates from Activity service via the internal endpoint (shared secret header) or RabbitMQ (`RABBITMQ_URL`): queue `leaderboard_queue`, one retry, then dead-letter exchange `<exchange>.dlx` → `leaderboard_queue.dead`. The consumer reconnects on any failure, including a refused first connection; `/health` reports its state.
- `/internal/leaderboard/update` requires `event_id`; returns 201 when applied, 200 with `applied: false` for a duplicate.
- Optional Redis cache keyed `leaderboard:global` / `leaderboard:monthly:<YYYY-MM-01>`, invalidated after each applied event.

### 3.4 API Gateway (`services/api-gateway`)

**Purpose**: The only service clients talk to. Stateless: it holds no data and makes no
authorization decisions; each backend service verifies the token and role itself.

**Behaviour**
- Explicit pass-through routes for the public, user and admin endpoints of auth, activity and
  leaderboard (route table in `api-gateway/README.md`). Method, query, body and
  `Authorization` are forwarded unchanged; status, body and `Retry-After` come back unchanged.
- Web sessions ([ADR 0008](adr/0008-web-session-cookie.md)): with `X-Session-Mode: cookie` on
  login/refresh/logout the gateway keeps the refresh token in an httpOnly, Secure,
  `SameSite=Strict` cookie on `Path=/v1/auth` instead of the JSON body, and reads it back on
  refresh/logout (only with that header and an allowed `Origin`; else 403 `csrf_rejected`).
  auth-service is unaware: it always gets and returns `{refresh_token}` bodies. Mobile clients
  keep the body tokens in secure storage. CORS allows credentials, so only an explicit origin
  list (never `*`).
- Never exposed: `/internal/...`, `/auth/verify`, JWKS. Path ids are validated as UUIDs, so
  requests can only reach declared downstream paths.
- `GET /me/summary` calls auth, activity and leaderboard concurrently; stats and rank degrade
  to `null` (listed in `unavailable`) if their service fails.
- `GET /me/milestones` calls activity-service (the caller's milestones) and community-service (the
  shared ones) concurrently; either part is `null` and listed in `unavailable` when it fails.
  Nothing is stored for them: both are derived on read ([ADR 0014](adr/0014-milestones-derived-on-read.md)).
- `GET /me/story` returns community-service's story of the last full week and adds the activities'
  titles and categories. Derived on read as well ([ADR 0015](adr/0015-weekly-story.md)).
- `GET /me/export` calls the export of each entry in the personal-data registry
  (`eco_common.personal_data`, [ADR 0012](adr/0012-personal-data-service-registry.md)) with the
  caller's token and returns one JSON
  file; unlike the summary it is never partial (any failure: 503 `export_unavailable`).
- `GET /community/activities` (and `/{id}`) add each activity's `title` and `category` from
  activity-service's public catalogue (`GET /activities/`), cached in memory for
  `ACTIVITY_NAMES_TTL_SECONDS` and read in one call (pages of 200), never per row; null when the
  activity is no longer listed. Best effort: the last names stay if the catalogue is down, ids
  it couldn't resolve are remembered (no early re-read for them), no request waits for a
  refresh once names are loaded, and the feed never fails for it. Names are looked up when read, not stored with the counters, so
  a renamed activity shows its new name and a deactivated one none.
- `GET /community/goal` keeps community-service's answer in memory for about 30 s (one copy,
  the same for everyone); goal writes through the gateway drop it. A new log's
  `goal_contribution` is the log's own impact in the goal's metric, from that copy (or one fetch
  bounded at 1 s, else null): display only, never added to the goal's progress, which
  community-service computes from its counters.
- `GET /community/recent` keeps community-service's longest list (20 groups) for about 30 s and
  answers each `limit` with its first items, adding `title` and `category` from the same
  activity names (never dropping or reordering a group for them).
- Errors: downstream 4xx pass through; 5xx → 502, unreachable → 503, timeout → 504, with no
  internal URLs in the response.
- One pooled HTTP client per downstream service; `GET /health` (liveness) and
  `GET /health/ready` (all downstream health checks).
- The public contract is `api-gateway/openapi.json`: every `/v1` body and error is described by
  docs-only models in `api-gateway/app/api/schemas` that mirror the services' schemas (the
  gateway still forwards bodies unparsed and returns them byte for byte). The black-box runner
  checks every response against it (`tests/blackbox/bbt/contract.py`), so a service change that
  the spec doesn't follow fails there.

**Cross-service contract (headers the gateway sends downstream)**
- `X-Request-ID`: from the caller (or nginx) if valid (`[A-Za-z0-9._-]{1,128}`), else
  generated; returned to the caller. Every service applies the same rule
  (`eco_common.request_id.RequestIdMiddleware`), returns the id, logs it as `request_id` on
  every record written while handling the request, and forwards it on its own calls to other
  services (activity → auth `/auth/verify` and the leaderboard HTTP fallback, leaderboard →
  auth profiles, auth → the deletion calls), so one id follows a request through every log.
  Calls made outside a request carry none: the auth deletion calls carry it only when run
  from the deletion request's background task, not from the polling worker, and the award
  outbox worker's retries carry none. An unhandled error keeps the id in its `Unhandled error`
  log and on the 500. `activity.logged` events carry the submission's id as `correlation_id`:
  the award outbox stores it with the award, so worker retries send it too (null outside a request).
- `X-Forwarded-For`: the caller's address as resolved by the gateway (one value, never a
  client-supplied header). Backend services trust it via uvicorn's `FORWARDED_ALLOW_IPS`
  (`*` in the Docker stack, where they aren't published), so rate limits and the audit log see
  real users. The gateway itself only trusts its own proxy (`FORWARDED_ALLOW_IPS`, default
  `127.0.0.1`).

### 3.5 Events and service boundaries
- **Events** ([ADR 0010](adr/0010-versioned-event-envelope.md)): every event is one versioned
  envelope (`event_id`, `event_type`, `schema_version`, `occurred_at`, `producer`,
  `correlation_id`, `data`) on the `eco.events` exchange, with its schema in
  `eco_common/contracts/events/` (exported to `contracts/events/` by `make event-schemas`) and a row
  in the event catalogue ([events.md](events.md)). Today's
  `activity.completed` (flat body) moves to `activity.logged` v1 in steps; the leaderboard
  consumer already reads both (step 1), the RabbitMQ producer publishes the envelope with the flat fields kept next to it (step 2); the HTTP fallback is frozen.
- **Boundaries** ([ADR 0011](adr/0011-service-boundaries-and-split-triggers.md)): at most seven
  services by Phase 6 (auth, activity, community, gateway, notification, environment,
  assistant); new features are modules inside a service, and a service is split only when a
  trigger listed in the ADR happens. The gateway composes reads and never coordinates writes
  (the six rules in the ADR). No environment-service before the data sources' licences are
  checked.

### 3.6 Data ownership and personal data
Every table, its owner, who else sees it and how, and how export and account deletion
([ADR 0007](adr/0007-account-deletion.md)) treat it. No service reads another's tables
([ADR 0002](adr/0002-service-per-database-and-shared-lib.md)). Export: the gateway's
`GET /v1/me/export` joins, from the registry (ADR 0012), `profile` (auth `/users/me/export`),
`activities` (activity `/activities/my/export`) and `community` (leaderboard
`/leaderboard/me/export`). Delete: auth deletes its own rows at once and its `account_deletions` worker calls `DELETE
/internal/users/{id}` of every service in `eco_common.personal_data.PERSONAL_DATA_SERVICES`
that deletes (activity, then leaderboard), plus the picture step, one `account_deletion_steps`
row each ([ADR 0012](adr/0012-personal-data-service-registry.md)). A new service with personal
data adds an entry there. A new table or store holding
a person's data adds a row here in the same PR.

Conformance tests (each service's `tests/test_personal_data_tables.py`, ADR 0012): every column
holding a person's id is declared in the service's `app/personal_data.py` `PERSONAL_DATA_TABLES`
(table -> column -> `delete`, `anonymise` or `keep: <reason>`). The test reads the Flyway-built
schema and fails on an undeclared uuid column named `user_id`, `*_user_id`, `principal_id`,
`created_by` or `updated_by`, or a declared column that no longer exists (other names, like
`users.id` or snapshot entries in JSONB, are declared by hand). A second test seeds a row for
every `delete`/`anonymise` column for one person, runs the deletion (auth: `DELETE /users/me`;
others: `DELETE /internal/users/{id}`) and fails if any of them still contains the id. A third
checks the registry's `export_path` (and internal delete) is served and refuses anonymous calls.
Limits: the automatic check finds only uuid columns matching the name pattern. Emails, IP
addresses, user agents, JSONB and ids under other names must be declared by hand (auth declares
the `audit_events` fields, and its seed test searches for the email, IP and user agent too).

| Owner | Table / store | Personal data | Read by others via | Export | Account deletion |
| --- | --- | --- | --- | --- | --- |
| auth | `users` | email, display name, password hash, role, visibility, settings, avatar URL, verified time | `/auth/verify` (activity), JWKS / public key (leaderboard), `/internal/users/profiles` (leaderboard: public people's names and pictures) | yes, without the hash | row deleted at once |
| auth | `refresh_tokens` | token hashes, times | none | no (secrets) | cascade with the user |
| auth | `audit_events` | id, email, IP, user agent per security event | none | events with the person's id | id, email, IP and user agent cleared (by id or email); rows kept |
| auth | `account_deletions` | the deleted id, times, last error | none | n/a | row deleted when every step is done |
| auth | `account_deletion_steps` | the deleted id, step, attempts, times, error (no response body) | none | n/a | cascade with its `account_deletions` row |
| auth | object storage `avatars/<user_id>/` | profile pictures | public URL, only for public people (ADR 0006, 0009) | `avatar_url` | prefix swept (`avatar` step) |
| auth | Redis rate-limit keys (and the same counters in-process) | hashed identifiers | none | no | expire with their window |
| activity | `activities` | `created_by`/`updated_by`: an admin's id | public catalogue `GET /activities/` (gateway names cache) | no | kept (provenance; ADR 0007) |
| activity | `user_activities` | every log: activity, notes, proof URL, attributes, points, impact, idempotency key, when it was logged and done | `activity.logged` event (leaderboard); the caller's own day (gateway `together`) | yes | deleted, under the per-person log lock |
| activity | `favourite_activities` | a person's favourites and order | none | yes | deleted |
| activity | `award_outbox` | user id, activity, points, impact until delivered | sent as `activity.logged` | no (transient) | pending rows deleted |
| activity | `deleted_users` | bare id of a deleted account (tombstone) | none | n/a | written by the deletion; kept |
| activity | `activity_logs` | `actor_id` (reviewer) | none | no | unused table (known issue 2); cascades with its log |
| leaderboard | `user_scores` | total and monthly points | `/leaderboard/*` (rank, public people named) | yes | deleted |
| leaderboard | `score_events` | id, activity, points, impact, time per event | none | yes | id replaced by a stand-in; rows kept for idempotency |
| leaderboard | `activity_daily_people` | who did an activity on a day | counts only (`/community/*`) | yes (`counted_in`) | id replaced by the stand-in |
| leaderboard | `activity_daily_cheers` | who cheered which activity on a day | counts only | yes | deleted |
| leaderboard | `leaderboard_snapshots` | ranked entries with ids | none | the person's entries | id replaced by the stand-in |
| leaderboard | `circle_members` | which circles a person is in, role, join date, consent, agreement to show a pair's numbers, the idempotency key they started it with | `/circles` (behind `CIRCLES_ENABLED`): the caller's own membership and a member count; to members, each other's name, role and member reference | yes (`circles`: own membership only) | deleted; the longest-standing member becomes owner, an empty circle closes |
| leaderboard | `circle_removals` | who was removed from a circle, their name then, when, and when it was lifted | the circle's owner: name then and date | yes (`circle_removals`: the circle's name then and the date) | deleted; names also cleared when the owner changes or lifts it |
| leaderboard | `user_blocks` | who blocked whom, the blocked person's name then, when | the blocker: name then and date | yes (`circle_blocks`: the date only) | deleted in both directions |
| leaderboard | `circle_week_totals` | none (a circle's logs per week and day) | `/circles/{id}`: sums per week, to members, only days that ended after the one they joined | n/a | today's rows go when the circle stops counting; all of them when it closes |
| leaderboard | `circle_challenges`, `circle_challenge_totals` | none (a circle's goal; its logs and impact per day) | `/circles/{id}`: the goal, and sums to members, only days that ended after the one they joined; `reached` of a finished one is about all days | n/a | today's totals go when the circle stops counting; all of it when it closes |
| leaderboard | `circle_reports` | who reported whom, why, when, the circle's name | `/admin/circles/reports` (`super_admin`) | yes (`circle_reports`: the person's open ones, without whom) | the person's id is cleared, as either side; the report stays. Both ids are also cleared once it is handled |
| leaderboard | `activity_daily_totals` | none (aggregates) | `/community/*` | n/a | untouched |
| leaderboard | `deleted_users` | bare id of a deleted account (tombstone) | none | n/a | written by the deletion; kept |
| leaderboard | Redis board cache | top-page ranks with ids | `/leaderboard/*` | n/a | cleared by the deletion; if Redis is away then, gone after `CACHE_TTL_SECONDS` (60 s) |
| leaderboard | Redis `story:together:*` (or in-process) | none: a week's sums and counts, of 10 people or more only | `/community/me/story` | n/a | expires in 5 min; never held ids of people |
| leaderboard | in-process recent-groups cache | counts per (activity, window), groups of 3+ only | `/community/recent` | n/a | expires in 60 s; never held ids |
| leaderboard | in-process profile cache | public people's names and pictures | none | n/a | expires in `PROFILE_CACHE_SECONDS` |
| leaderboard | in-process circle names cache | names of people in circles, whatever their visibility | none | n/a | expires in 30 s |
| leaderboard | Redis `circle_codes:*`, `circle_reports:*`, `circle_challenges:*` (or in-process windows) | hashed user id, times of the last invite tries, reports and new challenges | none | no | expire after a minute; in-process at most 10,000 people |
| gateway | in-memory activity names cache | none | none | n/a | n/a |
| RabbitMQ | `leaderboard_queue`, `leaderboard_queue.dead` | `activity.logged` and legacy `activity.completed` bodies (user id, activity, points, impact, time) | leaderboard consumer | no | not covered: a dead-lettered body stays until someone purges it (operations runbook) |

## 4. Shared Components (`common/eco_common`)
- **Configuration**: `SettingsManager` supporting layered config (YAML, env vars, optional AWS SSM).
- **Database**: Thread-safe sync/async session pools with connection reuse, disposal helpers.
- **Logging**: Console and JSON formatters with sensitive field redaction.
- **Rate Limiting**: 
  - In-memory `SlidingWindowRateLimiter` for single-node dev/tests.
  - `RedisSlidingWindowRateLimiter` for distributed environments, exposed via shared API.
  - `FallbackRateLimiter`: Redis while it answers (0.5 s per call), else in-process. Used for submissions and circles.
- **Enums**: Common role definitions (`UserRole`) and audit event taxonomy.

## 5. Testing & Quality
- Unit/integration tests with `pytest` (e.g., `auth-service/tests/test_auth_endpoints.py` verifies all flows).
- Tests run on a Postgres database built by Flyway; tables are truncated between tests, and a drift test compares models with the migrated schema ([testing](testing.md)).
- Rate limiting and background tasks covered implicitly through FastAPI `TestClient`.
- Lints/formatters available via Poetry dev dependencies (`ruff`, `black`).
- Black-box API suites (`tests/blackbox`) exercise a deployed system through the gateway only; CI runs them against the Docker stack, and `make k8s-blackbox` against minikube.

## 6. Observability & Logging
- Consistent logger usage (`get_logger(__name__)`) across services.
- Extra metadata sanitized (`email`, `token`, `password` etc. replaced with `[redacted]`).
- Uvicorn loggers propagate to root handler after `setup_logging()`; environment variables (`LOG_LEVEL`, `LOG_FORMAT`) customizable.
- HTTP client operations make use of `httpx` logging integration automatically.

## 7. Configuration & Deployment Notes
- Each service expects a `config.yml`; `CONFIG_FILE` env var can point to env-specific files.
- Auth service config highlights:
  - Database credentials (`POSTGRES_*`), JWT key paths (`JWT_PRIVATE_KEY_PATH`, `JWT_PUBLIC_KEY_PATH`), Redis URL, SMTP settings, AWS SSM path overrides, object storage for pictures (`AVATAR_*`).
- Activity service config highlights:
  - `DATABASE_URL`, Auth/Leaderboard service URLs, rate-limiter window & Redis URL, request timeout.
- Migrations: `make migrate SERVICE=<name>` (Flyway in Docker); the Docker stack runs them before each service starts.
- Default dev setup leverages Poetry virtual environments and `uvicorn --reload` for local runs.
- Deployment targets: Docker Compose (`docker-compose.yml`) and Kubernetes (`infra/k8s`, Kustomize base + minikube overlay). On Kubernetes, migrations are Jobs (one per database), backends wait in an init container until `flyway validate` passes, secrets come from cluster Secrets, and only the gateway is routed by the ingress, plus object reads under `/ecorise-avatars/avatars/` from SeaweedFS's S3 port ([infra/k8s/README.md](../infra/k8s/README.md)).
- Production (decided, not built yet): one k3s server, one host for the web app and the API, Traefik with its own TLS certificates, images pinned by digest, encrypted nightly backups, and releases the server pulls itself ([ADR 0017](adr/0017-production-on-one-k3s-server.md)).

## 8. Security Posture
- Generic error messages for authentication/authorization failures prevent data leakage.
- Passwords hashed using bcrypt; enforced policy ensures entropy.
- Access tokens restricted to 15 minutes (configurable), refresh tokens 7 days; hashed and rotated to deter replay.
- Logout revokes the refresh token (`/auth/logout`, or every one with `/auth/logout-all`); access
  tokens are not revocable and stay valid until they expire. On the web the refresh token is in
  an httpOnly cookie JavaScript can't read (XSS can't steal it), on mobile in Keychain/Keystore
  ([ADR 0008](adr/0008-web-session-cookie.md)).
- Activity logs require valid JWTs; admin roles are enforced via dependencies. `org_admin` may
  manage the activity catalogue; whatever shows other people's data (user list, submissions) is
  `super_admin` only until organisations scope it (Phase 5).
- Logging sanitization limits exposure of PII/secrets in logs.
- Account deletion needs the password again; afterwards login, refresh and every token checked by
  auth-service or activity-service stop at once. community-service checks tokens locally, so an
  access token keeps working there until it expires (at most `ACCESS_TOKEN_EXPIRES_MIN`); it
  then finds no data ([ADR 0007](adr/0007-account-deletion.md)).

## 9. Recent Enhancements
- Introduced Redis-backed sliding window limiter + graceful fallback logic.
- Added `created_by` / `updated_by` provenance to both activity and auth user models.
- Adjusted API responses to generic phrasing; tests updated accordingly.
- Activity logging auto-approves submissions, queues leaderboard updates via FastAPI background tasks, and adds paginated admin review filters.
- Updated `.http` request collections to match new endpoints and token capture flows.

## 10. Next Steps & Considerations
- Deploy Redis in non-dev environments to enforce distributed rate limits.
- Expand automated test coverage for new admin filters/background job outcomes.
- Consider centralised observability stack (metrics, traces) as services grow.

---
Prepared to provide a consolidated snapshot of the EcoRise Auth and Activity services’ functionality, APIs, and underlying technology stack. Update this document alongside architectural or feature changes to keep stakeholders aligned.
