# Testing

## Running

```bash
make deps-up                            # once: Postgres (with the test databases) in Docker
make test SERVICE=auth-service          # rebuild that service's test DB with Flyway, then pytest
make test SERVICE=auth-service ARGS="tests/test_auth_endpoints.py -k login -x"   # targeted
make test-all                           # every service + eco_common
```

`make test` runs `flyway clean migrate` on the service's `*_test` database, so every run starts
from exactly the schema the migrations produce, then sets `TEST_DATABASE_URL` and runs pytest.
Flyway (`make test`, `test-db`, `migrate`, `migrate-info`) starts Postgres if it isn't running but
never recreates it (`up --no-recreate --wait postgres`, then `run --no-deps`): parallel worktrees
share `gp_postgres`, and a recreate would cut every other test run's connections. To apply a change
to `docker-compose.deps.yml`, run `make deps-up` deliberately.
To run pytest yourself, export the URL first:

| Service | `TEST_DATABASE_URL` |
| --- | --- |
| auth-service | `postgresql+psycopg://auth_user1:Auth123@localhost:5432/auth_service_test` |
| activity-service | `postgresql+psycopg://activity_user:activity_pass@localhost:5432/activity_service_test` |
| leaderboard-service | `postgresql+psycopg://leaderboard_user:leaderboard_pass@localhost:5432/leaderboard_test` |
| api-gateway | not needed (no database) |

Without it, DB tests fail at setup with a message telling you to use `make test`.

## How the suites are isolated

Tests use a **real Postgres database built by Flyway**, never `metadata.create_all()`, so they
exercise the same schema production runs (JSONB, enums, `timestamptz`, `ON CONFLICT`). Every
table is truncated between tests (`eco_common.testing.truncate_all`). Tests never need Redis,
RabbitMQ, the network or another running service.

| Service | Config | External calls |
| --- | --- | --- |
| auth-service | built in `tests/conftest.py` (also writes a test RSA key pair) | none |
| activity-service | `tests/test_config.yml` forced via `CONFIG_FILE` | users injected via `make_admin_user` / `make_regular_user`; rate limiter replaced; leaderboard client mocked with `respx` |
| leaderboard-service | `tests/test_config.yml`, `INTERNAL_SECRET` set in `conftest.py` | auth bypassed with `app.dependency_overrides[get_token_payload]` |
| api-gateway | the service's `config.yml` | downstream services mocked with `respx` |
| common | none | Redis limiter tests run only when `TEST_REDIS_URL` is set (CI sets it) |

## The schema drift test

Each database service has `tests/test_schema_drift.py`. It compares the SQLAlchemy models with
the migrated database (`eco_common.testing.schema_diff`, built on Alembic's comparator; Alembic
is a dev-only dependency for this) and fails listing every difference: a missing column, a
wrong type, a nullable mismatch, an extra index. This is what keeps hand-written SQL migrations
and the models in step. When it fails, fix the model or add a migration; never loosen the test.

## Writing tests

- Put tests in the service's `tests/`, named `test_<area>.py`.
- Reuse the fixtures in `conftest.py`. Don't open real network connections.
- Cover the failure paths too: 401/403 for auth, 422 for validation, downstream outages.
- A bug fix starts with a test that reproduces it. Check it fails without the fix.
- Concurrency matters for scoring: `leaderboard-service/tests/test_scoring_guarantees.py`
  shows how to fire concurrent requests against the real database.

## Black-box tests

`tests/blackbox/` checks a running system from the outside, through the gateway only: YAML
suites of requests and expected responses (setup, tests with follow-up checks, cleanup), run
against any base URL with admin credentials. `make blackbox` runs them against the local
stack; see [its README](../tests/blackbox/README.md) for other environments and the format.
The `smoke`/`readonly` tags are safe against production.

## CI

`.github/workflows/ci.yml`, on pushes to `develop`/`main` and on every PR.

**What runs.** A first job (`changes`) diffs the PR's merge commit against the base branch
and turns each job on only if its area changed; pushes to `develop`/`main` always run
everything. Agent files (`.claude/**`) and docs (`docs/**`, `*.md`) run nothing, except a
markdown file under `.github/`, `services/` or `packages/`, which runs that area. The rules are
in `.github/scripts/ci_changes.sh` (self-test: `.github/scripts/test_ci_changes.sh`, also run
by the job); renames count both paths.

| Changed | Runs |
|---|---|
| `services/<svc>/**` | that service's tests and lint, black-box |
| `services/<svc>/db/**` | also that service's Flyway job |
| `services/api-gateway/**`, `packages/api-client/**` | also API contract, TS client and app e2e |
| `apps/**`, `packages/**` | app (Expo) and web end-to-end |
| `.nvmrc`, `.node-version`, `package.json`, `pnpm-workspace.yaml` | TS client and app |
| `monitoring/**` | monitoring |
| `tests/blackbox/**`, other `services/**` (nginx, `Dockerfile.migrations`) | black-box |
| `contracts/**` | event contracts, eco_common (it tests them), activity and leaderboard (they consume events) |
| `services/common/**`, `.github/**`, `Makefile`, `docker-compose*.yml`, `services/Dockerfile`, `pnpm-lock.yaml`, any `pyproject.toml`/`poetry.lock` (at any depth), `.python-version`, `infra/local/**` | everything |

Anything else (`infra/k8s/**`, editor files) runs nothing. A last job, **`ci-ok`**, needs every
other job: it fails if any failed or was cancelled and passes when they succeeded or were
skipped. **Branch protection should require only `ci-ok`**: a skipped job never reports
green, so requiring it would block the merge. A new job must be added to `ci-ok`'s `needs`.

The jobs:

- **Per service** (auth, activity, leaderboard, gateway): a Postgres 15 service container, the
  databases from `infra/local/postgres-init.sql`, Flyway `migrate` on the test database, then
  `ruff check app`, `pylint app --errors-only` and `pytest --cov` (drift test included).
- **eco_common**: pytest with a Redis service container. It includes the event contracts
  (`tests/test_event_contracts.py`): fails if `contracts/events/` is stale (`make event-schemas`),
  and validates the committed examples against their JSON Schemas.
- **Event contracts** (pull requests): fails on a breaking change to `contracts/events/` against
  the base branch (`docs/events.md`, "Breaking-change check").
- **API contract** (pull requests): compares the gateway's `openapi.json` with the base branch's using oasdiff and fails on breaking changes. `.github/scripts/contract_filter.py` (unit-tested in the same job) decides: it fails on every error except `new-required-request-property` and `request-body-additional-properties-narrowed` on a body that was the untyped `{"type": "object"}` placeholder on the base branch (documenting fields the service always required; `additionalProperties: false` only where the model forbids extra keys). The gateway's own tests fail if `openapi.json` is stale (`make openapi`).
- **Black-box**: builds and starts the full Docker stack and runs every suite (JUnit report uploaded); every response is also checked against the gateway's `openapi.json` (contract check, `tests/blackbox/README.md`).
- **Flyway migrations**: for each service, `migrate` on an empty database, `validate`, and a
  second `migrate` that must report the schema is up to date.
