# activity-service — agent notes

Activity catalogue, user submissions and scoring. Read the root `CLAUDE.md` first.

- Entry point: `app/main.py`. All routers are mounted under `API_V1_PREFIX` (default `/activities`); health at `GET /health`.
- Routes: `app/api/routes/activities.py` (catalogue CRUD), `submissions.py` (user logs, stats), `admin.py` (review).
- Auth: `app/core/security.py`. Tokens are verified by calling auth-service `/auth/verify`
  through `app/services/auth_client.py`. Use `require_role(UserRole...)` for admin endpoints.
- Scoring rules (`fixed`, `linear`, `formula`, `jsonata`): `app/services/scoring.py`. Submission
  attributes are validated against the activity's `metadata_schema`.
- Points leave this service via `app/services/message_bus.py` (RabbitMQ, when `RABBITMQ_URL` is set)
  or `app/services/leaderboard_client.py` (HTTP fallback, currently broken: see `docs/known-issues.md`).
- Async SQLAlchemy. Models in `app/models/`, schemas in `app/schemas/`, session helpers in `app/db/`.
- Rate limiting for submissions: `app/utils/rate_limit.py`.

## Rules specific to this service
- Scoring must be deterministic and safe. Don't add new `eval`/`exec` on user or admin input.
  The existing `formula` rule still uses a restricted `eval`, which is a known issue, not a pattern
  to copy. Add a test for every new rule type or edge case (missing field, null result, min/max caps).
- Users may log the same activity more than once (migration `c61ef9207f1f`). Older docs that
  describe duplicate prevention are out of date.
- Leaderboard notification failures must not fail the user's submission.
- Tests: `tests/conftest.py` forces `tests/test_config.yml` and an aiosqlite DB, and stubs config,
  auth and the rate limiter. Run `poetry run pytest` from this directory.
