# Known issues and tech debt

Found while reorganizing the repo (2026-12-22). When you fix one, delete its entry in the same PR.
Issues already fixed on the `chore/repo-organization` branch are listed at the bottom for context.

## Bugs

### 1. Activity → Leaderboard HTTP award path is broken
`services/activity-service/app/services/leaderboard_client.py`
- Posts to `/leaderboard/update`, but the endpoint is mounted at `/internal/leaderboard/update`, so it gets a 404.
- Sends no `X-Internal-Secret` header, so it would get a 401 even with the right path. activity-service has no `INTERNAL_SECRET` setting.
- Accepts only 200/202, but the endpoint returns 201.

Points only reach the leaderboard when `RABBITMQ_URL` is set. No test covers this path end to end.

### 2. `formula` scoring rule uses `eval`
`services/activity-service/app/services/scoring.py`: `eval(expression, {"__builtins__": {...}}, metadata)`.
Restricting builtins does not sandbox `eval` (attribute walks like `().__class__.__mro__` escape it).
Only admins set the expressions, but an admin account compromise becomes code execution in
the service. Replace it with an AST-whitelisting evaluator or with the existing `jsonata` rule type.

### 3. Docs still claim one submission per activity
Migration `c61ef9207f1f` ("unique activity title and allow repeat submissions") deliberately lets
users log an activity more than once, but `docs/architecture.md` and older READMEs still describe
duplicate prevention. Update the docs (and decide whether any rate or daily cap is wanted).

### 4. `auth-service/manage.py` is stale
It imports `SessionLocal` and `engine` from `app.db` and sets `User.is_admin`, none of which exist.
Use `app/bootstrap.py` instead; delete or rewrite `manage.py`.

## Infrastructure

### 5. Root `docker-compose.yml` cannot run
- Only activity-service has a `Dockerfile` (auth, leaderboard and gateway don't). It probably can't
  build either: `eco-common` is a path dependency on `../common`, which is outside its build
  context and isn't copied in. It also copies `pyproject.toml` without `poetry.lock`.
- `auth-service` uses `env_file: ./services/auth-service/.env`, which doesn't exist.
- Env var names don't match the settings models (`JWT_JWKS_URL`, `ACTIVITY_DATABASE_URL`, `AUTH_BASE`, ...).
- No Redis or RabbitMQ in it (they're in `docker-compose.deps.yml`), and no leaderboard database.

### 6. Port conventions disagree
Local convention used by docs and the Makefile: auth 8000, activity 8004, leaderboard 8005, gateway 8080.
But `activity-service/config.yml` points `LEADERBOARD_SERVICE_URL` at `:8003`, and `auth-service/config.yml` sets `APP_PORT: 8004`.

### 7. CI not yet proven on GitHub
Every CI step passes locally (lint, tests under a `--no-root` install, Alembic `upgrade head` on
Postgres 15), but the workflows haven't run on GitHub yet. `ci.yml` triggers on pushes to `main`,
which isn't the integration branch, and PRs into `develop` run both workflows' tests.

## Security hygiene

### 8. Private keys are committed
`services/auth-service/keys/private.pem` and `services/api-gateway/app/keys/private.pem` are tracked
in git (the gateway keys aren't referenced by any code). Treat them as compromised: use fresh keys
for any shared or deployed environment, stop tracking them, and generate keys locally (`make keys`).

### 9. Dev credentials in `config.yml`
Fine for local use, but anything deployed must override them via env vars or SSM.

### 10. Raw email addresses in logs
`services/auth-service/app/utils/notify.py` logs `extra={"to": to_email}`. The redaction filter
doesn't cover the `to` key, so recipients' emails end up in the logs.

## Tech debt

- FastAPI `@app.on_event` (deprecated) in auth, activity and leaderboard; migrate to `lifespan`.
- Each service duplicates `config_utils.py` and `logging_config.py` wrappers around `eco_common`.
- Leaderboard updates aren't delivered reliably (no outbox, no retry).
- `services/frontend`, `infra/`, `monitoring/` are placeholders.
- `activity-service/Dockerfile` pins Poetry 1.8.3, which can't read the `lock-version 2.1` lock files.

## Fixed on `chore/repo-organization` (2026-12-22)

- CI workflows were under `services/.github/` and never ran. Moved to the root, with paths fixed.
- CI pinned Poetry 1.8.3, but every lock file is `lock-version 2.1` (Poetry 2.x), so every install step would have failed. Now pinned to 2.4.3.
- CI installs with `--no-root`, so activity, leaderboard and gateway tests couldn't import `app`. Added `pythonpath = ["."]` to each pyproject's pytest config.
- `eco_common.SettingsManager` ignored `CONFIG_FILE` unless a path was passed explicitly, so auth's Alembic migration in CI used the dev `config.yml` and failed. Fixed, with tests in `services/common/tests/`.
- `eco_common` imported SQLAlchemy and FastAPI without declaring them. Both are now declared.
- Lint failures: ruff errors in auth and activity, ruff missing from api-gateway, and pylint `not-callable` false positives on SQLAlchemy `func`.
- Flaky leaderboard tests ("database is locked", about 1 run in 3): untracked `asyncio.create_task` cache refreshes. These now use FastAPI `BackgroundTasks`.
