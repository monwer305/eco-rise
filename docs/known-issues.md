# Known issues and tech debt

Last reviewed 2026-12-22. When you fix one, move it to "Fixed" in the same PR.

## Open

### 1. Awards can still be lost between activity and leaderboard (no outbox)
activity-service commits the submission, then publishes the event (or calls the leaderboard
over HTTP) in a background task. If RabbitMQ or the leaderboard is down at that moment the
failure is logged and the points never arrive. The receiving side is now safe to replay
(`score_events` keyed by `event_id`), so the fix is on the sending side: a transactional
outbox table in activity-service, or a periodic job that re-sends recent submissions.
Messages that reach the leaderboard but can't be processed go to `leaderboard_queue.dead`;
nothing alerts on that queue yet.

### 2. `activity_logs` table is unused
`app/models/activity_log.py` and the table exist, but no code writes to them.
Either wire it into the activity admin endpoints or drop it with a migration.

### 3. No daily cap on repeat submissions
Repeat submissions of the same activity are allowed by design (Alembic migration
`c61ef9207f1f`, carried into Flyway `V1`). The only brake is the per-user rate limit
(`RATE_LIMIT_SUBMISSION_PER_MINUTE`). Decide whether a per-activity daily cap is wanted.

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
before starting the new leaderboard-service. Fresh brokers (`make deps-reset`, the stack) are fine.

### 7. Activities with submissions can't be deleted (500)
`DELETE /activities/{id}` fails once anyone has logged the activity: the ORM sets
`user_activities.activity_id` to NULL before deleting the activity, which violates `NOT NULL`
(the database's `ON DELETE CASCADE` never gets the chance). Admins can only deactivate.
Decide the intended behaviour before fixing: cascading would also erase users' submission
history while their leaderboard points stay, so refusing with `409` (deactivate instead) is
probably right. Black-box test: `40_scoring_and_leaderboard.yaml` (xfail).

### 8. Activities accept negative points
`POST /activities/` and `PUT /activities/{id}` accept `points: -5`. Scoring clamps earned
points at 0, so it can't take points away, but the catalogue shows a negative value. Add
`ge=0` to the schemas. Black-box test: `30_activities.yaml` (xfail).

### 9. Leaderboard stops consuming if RabbitMQ isn't up when it starts
`app/workers/rabbitmq.py` retries a connection that drops, but if the *first* connection is
refused it logs `RabbitMQ consumer stopped unexpectedly` and never tries again, while the
service keeps reporting healthy. Its queue is then never declared, so activity-service's
score events are dropped and points never reach the leaderboard (HTTP fallback only covers
a failed publish). Workarounds in place: Docker Compose waits for RabbitMQ's AMQP port, and
on Kubernetes an init container does. Fix: retry the initial connect, and report the
consumer's state in `/health`.

## Tech debt

- Each service duplicates `config_utils.py` and `logging_config.py` wrappers around `eco_common`.
- Pydantic class-based `Config` is deprecated (warnings in activity, leaderboard, gateway tests).
- SQLAlchemy is held below 2.1 in `eco_common`; upgrade all services together.
- `X-Request-ID` is logged by nginx and the gateway and sent downstream, but the backend
  services don't log it yet. Adding it to `eco_common.logging` would let one id follow a
  request through every service.
- `services/test.http` and the per-service `test.http` files call the services directly on their
  own ports, and `services/test.http` contains pasted (expired) tokens. Rewrite it against the
  gateway with request variables (`{{login.response.body.access_token}}`).
- `services/frontend` and `monitoring/` are placeholders; `infra/` has no Terraform yet.

## Fixed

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
