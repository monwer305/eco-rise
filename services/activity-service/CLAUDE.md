# activity-service — agent notes

Activity catalogue, user submissions and scoring. Read the root `CLAUDE.md` first.

- Entry point: `app/main.py`. All routers are mounted under `API_V1_PREFIX` (default `/activities`); health at `GET /health`.
- Routes: `app/api/routes/activities.py` (catalogue CRUD), `submissions.py` (user logs, stats,
  `/my/export`), `favourites.py` (`/my/favourites`), `admin.py` (review), `internal.py` (`/internal/users/{id}`, mounted without the
  prefix; checks `X-Internal-Secret`).
- Auth: `app/core/security.py`. Tokens are verified by calling auth-service `/auth/verify`
  through `app/services/auth_client.py`. Use `require_role(UserRole...)` for admin endpoints.
- Scoring rules (`fixed`, `linear`, `formula`, `jsonata`): `app/services/scoring.py`. Submission
  attributes are validated against the activity's `metadata_schema`.
- Impact (`activities.impact`, kg CO₂ etc.): `app/services/impact.py` validates definitions and
  computes a submission's impact when it's logged; it's stored with the submission.
- Light limits (`daily_limit`, `cooldown_seconds`) and `Idempotency-Key`: `app/services/limits.py`.
  `POST /log` takes a per-user advisory lock (`lock_user_logs`) before checking them, so keep
  every check that reads a person's earlier logs after that lock. Writes keyed by the person
  (`POST /log`, `PUT /my/favourites`, any new one) take it through `lock_live_user`, which also
  refuses a deleted account (`deleted_users` tombstone, written by the internal delete; generic
  401, never "deleted").
- Submissions leave this service only through the award outbox (`app/services/award_outbox.py`),
  every one of them, 0 points included (they still count in the shared numbers):
  `enqueue_award()` adds the award in the submission's transaction; it's sent right after the
  response and by a worker started in the lifespan, via `message_bus.py` (RabbitMQ, when
  `RABBITMQ_URL` is set) or `leaderboard_client.py` (HTTP, sends `X-Internal-Secret`). Both send
  `event_id` = the submission id, which the leaderboard uses to ignore duplicates. RabbitMQ
  messages are `activity.logged` v1 envelopes built from the eco_common contract models
  (`docs/events.md`), with the legacy flat fields kept until ADR 0010 step 3; the HTTP body is frozen.
  `enqueue_award()` stores `current_request_id()` in `award_outbox.correlation_id` (null outside a
  request); it becomes the envelope's `correlation_id`, since the worker sends outside the request.
- Async SQLAlchemy. Models in `app/models/`, schemas in `app/schemas/`, session helpers in `app/db/`.
- Rate limiting for submissions: `app/utils/rate_limit.py`. Always go through
  `get_submission_rate_limiter()`; importing the module attribute keeps the startup default.
- Migrations: `db/migrations/` (Flyway, see `/new-migration`).

## Rules specific to this service
- Scoring must be deterministic and safe. Never use `eval`/`exec` on user or admin input.
  `formula` rules go through `app/services/safe_expression.py` (AST whitelist); extend its
  whitelist deliberately and add a test for each new node or function. Add a test for every new
  rule type or edge case (missing field, null result, min/max caps). Points are never negative.
- Users may log the same activity more than once; that is by design. Limits are light and
  optional per activity, and a refusal's message stays kind (it thanks the person).
- Leaderboard notification failures must not fail the user's submission.
- Never send an award directly from a request: enqueue it. A send function must raise on any
  failure (the outbox deletes an award only when sending didn't raise); RabbitMQ publishes stay
  `mandatory` on a channel with `on_return_raises`, or unroutable awards are silently dropped.
- A logged activity can't be deleted (`409`), only deactivated.
- Account deletion and export (ADR 0007): every table holding a person's data must be covered by
  `GET /activities/my/export` and `DELETE /internal/users/{id}` (today `user_activities`,
  `award_outbox` and `favourite_activities`). Add a new one to both, with a test.
- A new table or column with a person's id must be declared in `PERSONAL_DATA_TABLES`
  (`app/personal_data.py`), with a seed in `tests/test_personal_data_tables.py` (ADR 0012).
- Tests: `tests/conftest.py` forces `tests/test_config.yml`, uses the Postgres test database
  (`TEST_DATABASE_URL`), and stubs auth and the rate limiter. Run `make test SERVICE=activity-service`
  from the repo root.
- Activity `metadata_schema` is checked when an admin saves it: anything the log validator can't
  apply (a list `type`, unknown types) is a 422 then, never a 500 at log time (QA found a 502).
  Check a value's type before using it as a dict key.
