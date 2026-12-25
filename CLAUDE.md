# EcoRise — guide for AI coding agents

EcoRise motivates people to keep doing environmentally friendly things by showing them they're
not alone and that their small contribution matters: users log activities and see others doing
the same and the impact everyone adds up to together. Points and leaderboards exist, but the
product is about belonging, not competition: read `docs/product.md` before designing a feature,
and `docs/roadmap.md` for what's planned. It is a Python monorepo of FastAPI microservices.

Read this file first. Each service also has its own `CLAUDE.md` with service-specific rules,
and `docs/` holds the longer reference material (start at `docs/README.md`).

Work is done by a saved agent team (manager, product, coder, frontend, infra, reviewer, security, qa, merger) in
`.claude/agents/`, started with `/task <description>`: see `docs/agent-workflow.md` for the loop
and the ground rules every agent follows. App work follows `docs/frontend-guidelines.md`.

## Layout

```
services/
  auth-service/         Identity provider: users, roles, RS256 JWTs, JWKS, refresh tokens, audit log
  activity-service/     Activity catalogue + user submissions + scoring; awards points to leaderboard
  community-service/  Global/monthly rankings, Redis cache, RabbitMQ consumer
  api-gateway/          Thin aggregation/proxy layer in front of the three services
  common/eco_common/    Shared lib: config loader, logging, DB pools, rate limiting, enums
  nginx/                Optional edge reverse proxy
  frontend/             Old placeholder (README only); the app is apps/client
apps/client/            Expo app (iOS, Android, web): Expo Router, NativeWind, TanStack Query
packages/ui/            Design tokens and shared components; packages/api-client/ generated from openapi.json
docs/                   Architecture, development, configuration, testing, conventions, ADRs
infra/k8s/              Kubernetes manifests (Kustomize base + minikube overlay); infra/local/ Postgres init
monitoring/             Prometheus alert rules (+ tests), Alertmanager, Grafana; see docs/operations.md
tests/blackbox/         Black-box API suites (YAML) run against any deployed environment
docker-compose.deps.yml Local Redis, RabbitMQ, MailHog
docker-compose.yml      Full stack (`make stack-up`)
Makefile                Entry point for common commands
```

Every service is an independent Poetry project (`pyproject.toml` + `poetry.lock`) that
depends on `eco-common` via a local path (`../common`, `develop = true`).
There is no root Python project: always run Python tooling from inside a service directory.

## Commands

Python 3.13 (pinned in `.python-version`) and Poetry 2.x are required. Lock files are `lock-version 2.1`; Poetry 1.x cannot read them.

```bash
make help                               # list targets
make install SERVICE=auth-service       # poetry install --with dev
make deps-up                            # Postgres + Redis + RabbitMQ + MailHog in Docker (needed for tests)
make test    SERVICE=activity-service   # rebuild the test DB with Flyway, then pytest (ARGS="-k name -x")
make lint    SERVICE=community-service # ruff check app + pylint --errors-only (what CI runs)
make format  SERVICE=api-gateway        # black + ruff --fix
make migrate SERVICE=auth-service       # Flyway migrate the dev database (migrate-all, migrate-info)
make run     SERVICE=auth-service       # uvicorn --reload on the conventional port
make stack-up                           # whole system in Docker, gateway on :8080 (needs `make keys`)
make blackbox                           # black-box API suites against the stack (tests/blackbox)
make monitoring-up                      # Prometheus :9090, Alertmanager :9093, Grafana :3001 (docs/operations.md)
make monitoring-check                   # validate monitoring configs, unit-test alert rules
make k8s-start && make k8s-up           # whole system on minikube (infra/k8s/README.md); make k8s-blackbox
```

Equivalent raw commands, from inside `services/<name>/`:
`poetry run ruff check app`, and `TEST_DATABASE_URL=... poetry run pytest tests/test_x.py::test_name -x`
(the per-service test URLs are listed in `docs/testing.md`).

Local ports: auth 8000, activity 8004, leaderboard 8005, gateway 8080.

## Rules

**Scope and boundaries**
- Each service owns its own database. Never import one service's `app` package from another
  service, and never read another service's tables. Talk across services over HTTP or RabbitMQ.
- Code shared by two or more services belongs in `services/common/eco_common`. A change there
  affects every service: run the tests of all services that use the touched module.
- Keep changes inside the service the task is about. Don't reformat unrelated files.

**Code**
- Python 3.13, type hints on all new functions, `from __future__ import annotations` at the top
  of modules (existing convention).
- FastAPI app is built by `create_app()` in `app/main.py`. Register routers there.
- Settings: add new keys to the service's `Settings` model in `app/config_utils.py`, give them a
  safe default where possible, and add them to `config.yml`, `config.ci.yml` and the tests'
  config. Read settings via `ConfigMapper.get()`, never `os.environ` directly.
- Metrics: `prometheus_client` counters/gauges named `ecorise_<what>_<unit>`, with no per-user
  label values; a new alert needs a test in `monitoring/prometheus/alerts.test.yml` and a runbook
  entry in `docs/operations.md`.
- Logging: `get_logger(__name__)` from the service's `app/logging_config.py`. Pass context in
  `extra={...}`; never log passwords, tokens or raw emails (the formatter redacts known keys,
  don't rely on it). Exception messages and tracebacks count: SQL errors quote their parameters,
  so every engine sets `hide_parameters=True` (a duplicate-email error on register logged the email).
- Roles come from `eco_common.enums.UserRole` (`user`, `org_admin`, `super_admin`). Don't
  hard-code role strings in new code.
- Auth errors must stay generic (no "user not found" vs "wrong password" distinctions).
- API shape (`docs/conventions.md#api-design`): errors use `eco_common.errors`
  (`{"error": {"code", "message"}}`; never return a body of your own), lists return
  `eco_common.pagination.Page`. The gateway's public API is `/v1`: after changing a gateway
  route run `make openapi` and commit `services/api-gateway/openapi.json`; CI rejects breaking
  changes to it (those need `/v2`).
- New lifecycle hooks: use FastAPI `lifespan`, not the deprecated `@app.on_event`.

**Database** (PostgreSQL 15, migrations with Flyway: see `docs/adr/0003-adopt-flyway.md`)
- Migrations are plain SQL in `services/<svc>/db/migrations/V<n>__<what_changed>.sql`, next
  number in that folder. Flyway settings (environments `dev` and `test`) are in
  `services/<svc>/db/flyway.toml`; every caller uses that file, don't pass `-url` etc. by hand. Any model change needs one, in the same PR (`/new-migration`).
- Never edit, rename or delete a migration that has been merged: Flyway checksums applied
  files and refuses to start. Fix mistakes with a new migration.
- The SQLAlchemy models must match the migrated schema. Each service's
  `tests/test_schema_drift.py` compares them and fails on any difference: fix the model or
  the migration, never the test.
- Never use `metadata.create_all()`; the schema comes only from migrations.
- Postgres-only types are fine (JSONB, `timestamptz`, enums). Timestamps are timezone-aware UTC.
- A new table or column holding a person's data must be covered by that service's data export
  and account deletion (`DELETE /internal/users/{id}`; ADR 0007).

**Tests**
- Every behaviour change needs a test in the service's `tests/`. Tests run against a real
  Postgres test database built by Flyway (`make deps-up` once, then `make test`); tables are
  truncated between tests. They must not need Redis, RabbitMQ or the network: use the
  fixtures in `tests/conftest.py`, and `respx` for HTTP mocking.
- A change to an endpoint's behaviour also needs its black-box suite in `tests/blackbox/suites/`
  updated (YAML; see its README). Known bugs are marked `xfail` there; remove the marker when
  fixing one (an xfail that passes is reported).
- Run the service's tests and lint before saying a change is done. If you could not run them,
  say so explicitly.

**Security**
- Never commit secrets, `.env` files or private keys. `config.yml` files hold dev-only values.
- Don't print or paste the contents of `*.pem`, `.env`, or credential values from config.
- Error tracking (`eco_common/observability.py`) sends only an allow-list: never local variables
  (`include_local_variables=False`: secrets sit in headers and settings), exception messages, log parameters
  or `extra`. A handled 5xx is captured too, not only a crash.
- Internal endpoints (`/internal/...`) must check the `X-Internal-Secret` header.
- Every port a compose file publishes binds `127.0.0.1:` unless it is the gateway: the dev
  stack runs with default credentials, and MailHog and the RabbitMQ UI were once open to the LAN.
- Never store or serve user-uploaded bytes as they came: decode and re-encode them (profile
  pictures: `services/auth-service/app/services/avatars.py`, ADR 0009). Detect the type from the
  bytes, never the filename or content type, and cap size and pixels before decoding.
  Pictures in object storage are personal data: export and account deletion cover them, and
  others see them only for public people (ADR 0006, 0007, 0009).

**Docs**
- When you change endpoints, update the service's `README.md` / `ENDPOINTS.md`.
- When you change architecture or a cross-service contract, update `docs/architecture.md`
  and consider adding an ADR in `docs/adr/`.
- If you discover a bug outside the task's scope, add it to `docs/known-issues.md` instead of
  silently fixing it.

## Git

- `develop` is the integration branch (PR target). Branch names: `feature/...`, `fix/...`, `chore/...`.
- Small, focused commits with imperative messages (`auth: add email verification endpoint`).
- CI (`.github/workflows/`) runs ruff, pylint (errors only) and pytest per service, the
  `eco_common` tests, and a Flyway migrate/validate job on Postgres 15. CI installs with
  `poetry install --no-root`; imports work through `pythonpath = ["."]` in each pyproject.
- Background work in request handlers: use FastAPI `BackgroundTasks`, not bare `asyncio.create_task`.

## Gotchas

- `config.yml` is resolved relative to the current directory, so run commands from the service
  directory or set `CONFIG_FILE` to an absolute path.
- Config precedence: YAML file < AWS SSM (if `CONFIG_SSM_PARAMETER_PATH` set) < env vars.
- activity-service verifies tokens by calling auth-service `/auth/verify`; community-service
  verifies locally with auth's public key (`keys/public.pem`). Regenerating auth keys means
  copying the new public key to community-service.
- Without `TEST_DATABASE_URL` the DB tests fail at setup with a message saying so: run them
  through `make test`, or export the URL yourself.
- A new setting or service that needs a value in Kubernetes: add it to the manifests in
  `infra/k8s/base/` (secret values go through `infra/k8s/scripts/secrets.sh`, never into YAML).
- Leaderboard score events must carry `event_id` (the submission id); duplicates are no-ops.
  They also carry `activity_id` and `impact`, and every submission is one (0 points too): the
  shared counters are built from them (ADR 0005). Impact metrics: `eco_common.enums.ImpactMetric`.
- Known broken things are listed in `docs/known-issues.md`. Check it before "fixing" something
  that looks wrong.
