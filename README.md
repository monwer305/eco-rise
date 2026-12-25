# 🌍 EcoRise

EcoRise motivates people to keep doing environmentally friendly things by showing them they're
**not alone**, and that **their small contribution matters**. People log what they did (planting a
tree, cycling instead of driving, joining a clean-up) and see the others doing the same and what
everyone adds up to together: "You and 214 others biked today. Together that's 3,100 km."
It's about belonging, not competition. See [docs/product.md](docs/product.md).

This repository is the backend: a Python monorepo of FastAPI microservices with a shared library.
Web and mobile apps are planned ([roadmap](docs/roadmap.md)).

> **Status:** early development. Core auth, activity and leaderboard flows work and are tested.
> Today it has activities, points and leaderboards; the shared-impact features are next.
> The apps and cloud infrastructure (Terraform) are not built yet.
> See [docs/known-issues.md](docs/known-issues.md) before relying on anything in production.

---

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Services](#services)
- [Tech stack](#tech-stack)
- [Repository layout](#repository-layout)
- [Getting started](#getting-started)
- [Try it: end-to-end walkthrough](#try-it-end-to-end-walkthrough)
- [Configuration](#configuration)
- [Testing and CI](#testing-and-ci)
- [Working with AI coding agents](#working-with-ai-coding-agents)
- [Roadmap](#roadmap)
- [Contributing](#contributing)

---

## Features

**Identity and access**
- Registration, login, refresh-token rotation, forgot/reset password
- RS256-signed JWTs with a public JWKS endpoint for other services
- Roles: `user`, `org_admin`, `super_admin`
- Password policy, bcrypt hashing, rate-limited login (Redis or in-memory), audit log of auth events

**Activities and scoring**
- An admin-curated catalogue of activities with categories, images and an on/off switch
- Per-activity `metadata_schema`, so submissions carry structured data (e.g. `trees_planted`, `distance_km`)
- Scoring rules: `fixed`, `linear` (field × multiplier with min/max caps), `formula`, and `jsonata` expressions
- Submissions with optional proof URL and notes, per-user stats, and an admin review list with filters

**Together: shared impact** (the point of the app, see [product](docs/product.md))
- Real-world impact per activity: kg CO₂, litres of water, kg of waste, trees, per log or per
  unit (`0.21 kg CO₂ per km`), added up for each person (`/my/stats`)
- Shared counters for today, this week, this month and all time: how many people, how many
  logs, and what it all adds up to, per activity and for everyone (`/v1/community/...`)
- Right after logging: "you and 213 others did this today" (`together` in the log response)
- Cheers: one tap to encourage everyone who did an activity today ("12 people cheered today's
  cyclists"), once per person per day
- People appear only as counts
- Privacy: everyone starts anonymous (counted, never named); people who choose `public`
  (`PATCH /v1/users/me`) are shown by display name on leaderboards

**Leaderboards**
- Global (all-time) and monthly rankings with pagination
- Rank lookup for the current user (`/leaderboard/me`)
- Optional Redis cache for the top N, plus persisted snapshots
- Takes in points from RabbitMQ events (`activity.completed`) or an internal HTTP endpoint

**Gateway**
- One public entry point for auth, the activity catalogue and logging
- `GET /me/summary` combines profile, activity stats and leaderboard position in one call

---

## Architecture

```
                         ┌─────────────────────┐
     client / frontend ─▶│     api-gateway     │ :8080
                         └──┬───────┬───────┬──┘
              /auth/*       │       │       │   /me/summary fans out to all three
            ┌───────────────┘       │       └────────────────┐
            ▼                       ▼                        ▼
   ┌─────────────────┐    ┌───────────────────┐    ┌──────────────────────┐
   │  auth-service   │◀───│ activity-service  │───▶│ leaderboard-service  │
   │     :8000       │    │      :8004        │    │       :8005          │
   │ issues JWTs     │    │ verifies tokens   │    │ verifies JWTs with   │
   │ JWKS endpoint   │    │ via /auth/verify  │    │ auth's public key    │
   └────────┬────────┘    └─────────┬─────────┘    └──────────┬───────────┘
        PostgreSQL              PostgreSQL               PostgreSQL + Redis
                                    │                         ▲
                                    └── RabbitMQ ─────────────┘
                                  exchange eco.events
                                  key activity.logged
```

Principles (see [ADR 0002](docs/adr/0002-service-per-database-and-shared-lib.md)):

- **One database per service.** Services never read each other's tables.
- **They communicate only over HTTP or RabbitMQ.** No service imports another's code.
- **Shared plumbing lives in `eco_common`:** config, logging, DB pools, rate limiting and role enums.
- **auth-service is the only token issuer.** The others verify its tokens.

**How a submission flows:** a user logs in through auth (via the gateway) and gets an access
token. They `POST /activities/log` with the activity's attributes. activity-service checks the
token with auth, validates the attributes against the activity's schema, computes points with the
scoring rule, and stores the submission. It then publishes `activity.logged` ([event catalogue](docs/events.md)) (or, without
RabbitMQ, calls the leaderboard's internal endpoint) with the submission id as `event_id`.
leaderboard-service records the event once, so a redelivered message never counts twice, and
updates the user's total and monthly scores in a single atomic statement.

Full detail: [docs/architecture.md](docs/architecture.md).

---

## Services

| Service | Port | Database | Responsibilities | Docs |
| --- | --- | --- | --- | --- |
| [auth-service](services/auth-service) | 8000 | `auth_service_db` | Users, roles, JWT + JWKS, refresh tokens, password reset, audit | [README](services/auth-service/README.md) · [Endpoints](services/auth-service/ENDPOINTS.md) |
| [activity-service](services/activity-service) | 8004 | `activity_service_db` | Activity catalogue, submissions, scoring, award events | [README](services/activity-service/README.md) · [Endpoints](services/activity-service/ENDPOINTS.md) |
| [leaderboard-service](services/leaderboard-service) | 8005 | `leaderboard` | Score totals, rankings, cache, event consumer | [README](services/leaderboard-service/README.md) · [Design](services/leaderboard-service/DESIGN.md) |
| [api-gateway](services/api-gateway) | 8080 | none | Public façade, aggregation | [README](services/api-gateway/README.md) |
| [common](services/common) | none | none | `eco_common` shared library | [CLAUDE.md](services/common/CLAUDE.md) |
| [nginx](services/nginx) | none | none | Optional edge reverse proxy | [README](services/nginx/README.md) |

### Main endpoints

| Service | Method & path | Who |
| --- | --- | --- |
| auth | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh` | public |
| auth | `POST /auth/forgot-password`, `POST /auth/reset-password` | public |
| auth | `GET /auth/verify`, `GET/PATCH /users/me` | user |
| auth | `GET /admin/users`, `PATCH /admin/users/{id}/role(s)` | super_admin |
| auth | `GET /.well-known/jwks.json`, `GET /health`, `GET /health/ready` (`/status` deprecated) | public |
| activity | `GET /activities/`, `GET /activities/{id}` | public |
| activity | `POST /activities/log`, `GET /activities/my`, `GET /activities/my/stats` | user |
| activity | `POST/PUT/DELETE /activities/...`, `PATCH /activities/{id}/activate` | admin |
| activity | `GET /activities/submissions` | super_admin |
| leaderboard | `GET /leaderboard/global`, `GET /leaderboard/monthly` | public |
| leaderboard | `GET /leaderboard/me` | user |
| leaderboard | `GET /community/impact`, `GET /community/activities[/{id}]` | public |
| leaderboard | `POST`/`DELETE /community/activities/{id}/cheers` | user |
| leaderboard | `POST /internal/leaderboard/update` | services (`X-Internal-Secret`) |
| leaderboard | `POST /admin/leaderboard/recalculate` | super_admin |
| gateway | every route above except `/auth/verify`, JWKS and `/internal/...`, plus `GET /me/summary` and `GET /health/ready` | as downstream |

Clients only ever need the gateway: it exposes the public, user and admin routes of all three
services under `/v1` (`/v1/auth/login`, `/v1/activities/`, ...; full list in
[its README](services/api-gateway/README.md)). Its committed `openapi.json` is the API contract,
and CI blocks breaking changes to it. Errors look the same everywhere
(`{"error": {"code", "message"}}`) and every list is a page (`{items, total, limit, offset}`):
see [conventions](docs/conventions.md#api-design). Every service serves
interactive OpenAPI docs at `http://localhost:<port>/docs`.

---

## Tech stack

| Area | Choice |
| --- | --- |
| Language | Python 3.13 |
| Web | FastAPI 0.110, Pydantic v2, Uvicorn |
| Data | PostgreSQL 15 (one database per service), SQLAlchemy 2.0 (sync in auth, async elsewhere) |
| Migrations | Flyway (plain SQL, run from Docker) + a models-vs-schema drift test |
| Messaging | RabbitMQ (`aio-pika`) |
| Cache / rate limits | Redis (optional; falls back to in-memory) |
| Auth | PyJWT / python-jose, RS256, bcrypt |
| Scoring | Schema-validated submission attributes, safe arithmetic formulas, JSONata expressions |
| Config | YAML + env vars + optional AWS SSM Parameter Store |
| Tooling | Poetry, pytest, ruff, black, pylint, pre-commit, GitHub Actions |

---

## Repository layout

```
eco-rise/
├── services/
│   ├── auth-service/          each service: app/, db/ (flyway.toml + migrations/), tests/, config.yml, pyproject.toml
│   ├── activity-service/
│   ├── leaderboard-service/
│   ├── api-gateway/
│   ├── common/eco_common/     shared library (path dependency of every service)
│   ├── Dockerfile             one image definition for every service (--build-arg SERVICE=...)
│   ├── nginx/                 optional reverse proxy
│   ├── frontend/              placeholder
│   └── test.http              cross-service journey (VS Code REST Client)
├── apps/client/               the app: one Expo codebase for iOS, Android and web (see its README)
├── packages/
│   ├── api-client/            typed TypeScript client, generated from the gateway's openapi.json
│   └── ui/                    design tokens and shared components of the app
├── docs/                      architecture, development, configuration, testing, conventions, ADRs
├── infra/local/               Postgres init script (databases + logins per service)
├── infra/k8s/                 Kubernetes manifests (Kustomize), minikube overlay
├── tests/blackbox/            Black-box API suites (YAML) and their runner
├── monitoring/                Prometheus alert rules, Alertmanager, Grafana dashboard
├── .github/                   CI workflows, PR template
├── .claude/                   Claude Code project settings and slash commands
├── docker-compose.deps.yml    Postgres, Redis, RabbitMQ, MailHog (+ Flyway) for local dev
├── docker-compose.yml         the whole system in Docker (make stack-up)
├── package.json / pnpm-*      the pnpm workspace (apps/*, packages/*)
├── Makefile                   common dev commands
├── CLAUDE.md / AGENTS.md      rules for AI coding agents
└── CONTRIBUTING.md
```

---

## Getting started

### Prerequisites

- Python **3.13** (e.g. `pyenv install 3.13`)
- Poetry **2.x** (`pipx install poetry`; CI pins 2.4.3, and the lock files need 2.x)
- Docker (Postgres, Redis, RabbitMQ, MailHog and Flyway all run in containers)
- `make` and `openssl`

### Fastest: everything in Docker

```bash
make keys        # dev JWT key pair (never committed)
make stack-up    # builds the services, migrates every database, starts it all
make monitoring-up   # optional: Prometheus, Alertmanager (alerts to MailHog) and Grafana on :3001
```

The gateway is on http://localhost:8080 (RabbitMQ UI :15672, MailHog UI :8025); jump to the
walkthrough below. `make stack-down` stops it (`ARGS=-v` also deletes its data). For day-to-day
development with hot reload, run the services on your machine instead:

### 1. Install dependencies

```bash
git clone git@github.com:monwer305/eco-rise.git && cd eco-rise
make install-all          # runs poetry install --with dev in every service
```

### 2. Start infrastructure

```bash
make deps-up              # Postgres :5432 · Redis :6379 · RabbitMQ :5672 (UI :15672) · MailHog :1025 (UI :8025)
```

Postgres creates a database and login per service on first start, plus a test database for each
(see [docs/development.md](docs/development.md)). A port already in use? `POSTGRES_PORT=55432 make deps-up`.

### 3. Keys, migrations, super admin

```bash
make keys                                  # dev JWT key pair (won't overwrite existing keys)
make migrate-all                           # Flyway: migrate the three dev databases
cd services/auth-service && CONFIG_FILE=config.yml \
  poetry run python -c "from app.bootstrap import bootstrap; bootstrap()" && cd -
```

The bootstrap creates the super admin from `SUPER_ADMIN_EMAIL` / `SUPER_ADMIN_PASSWORD` in `services/auth-service/config.yml`.

### 4. Run the services (one terminal each)

```bash
make run SERVICE=auth-service          # http://localhost:8000/docs
make run SERVICE=activity-service      # http://localhost:8004/docs
make run SERVICE=leaderboard-service   # http://localhost:8005/docs
make run SERVICE=api-gateway           # http://localhost:8080/docs
```

### Or run everything in containers

```bash
make keys && make stack-up     # Docker Compose, gateway on http://localhost:8080
make k8s-start && make k8s-up  # or minikube: see infra/k8s/README.md
```

---

## Try it: end-to-end walkthrough

Everything goes through the gateway, in the Docker stack and locally alike.

```bash
GW=http://localhost:8080/v1   # the public API is versioned

# 1. As the super admin (SUPER_ADMIN_* in services/auth-service/config.yml), create an activity
ADMIN_TOKEN=$(curl -s -X POST $GW/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"superadmin@example.com","password":"<SUPER_ADMIN_PASSWORD>"}' | jq -r .access_token)
ACTIVITY_ID=$(curl -s -X POST $GW/activities/ -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H 'Content-Type: application/json' -d '{
    "title": "Plant trees", "category": "OTHER", "points": 10,
    "metadata_schema": {"type":"object","properties":{"trees_planted":{"type":"integer","minimum":1}},"required":["trees_planted"]},
    "scoring_rule": {"type":"formula","expression":"min(trees_planted * 20, 200)"}
  }' | jq -r .id)

# 2. Register and log in as a user
curl -s -X POST $GW/auth/register -H 'Content-Type: application/json' \
  -d '{"email":"ana@example.com","password":"Gr33n-Planet!x","display_name":"Ana"}'
TOKEN=$(curl -s -X POST $GW/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"ana@example.com","password":"Gr33n-Planet!x"}' | jq -r .access_token)

# 3. Browse and log an activity (3 trees -> 60 points)
curl -s $GW/activities/ | jq
curl -s -X POST $GW/activities/log -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"activity_id\":\"$ACTIVITY_ID\",\"attributes\":{\"trees_planted\":3},\"notes\":\"Park clean-up\"}"

# 4. Profile, stats and rank together, and the public boards
curl -s $GW/me/summary -H "Authorization: Bearer $TOKEN" | jq
curl -s "$GW/leaderboard/global?limit=10" | jq
curl -s $GW/leaderboard/monthly | jq
```

For a fuller scripted journey, open `services/test.http` in VS Code with the REST Client extension.

> The dev password policy (`services/auth-service/config.yml`) needs at least 12 characters with
> upper, lower, digit and symbol. Points reach the leaderboard through RabbitMQ when it's running,
> otherwise over HTTP; either way it takes a moment, so poll `/me/summary` if it still shows 0.

---

## Configuration

Each service reads `config.yml` (or the file named by `CONFIG_FILE`), then AWS SSM overrides
(if `CONFIG_SSM_PARAMETER_PATH` is set), then environment variables. **Env vars win.**
Logging is controlled with `LOG_LEVEL` and `LOG_FORMAT=console|json`.

The `config.yml` files contain **development-only** credentials. Override them for any shared environment.
Full reference: [docs/configuration.md](docs/configuration.md).

---

## Testing and CI

```bash
make test SERVICE=activity-service    # one service
make test-all                         # everything
make lint SERVICE=auth-service        # ruff + pylint --errors-only, same as CI
```

Tests run against a real Postgres database that `make test` rebuilds from the Flyway migrations
each time (start it once with `make deps-up`). They need no Redis, RabbitMQ or network. A drift
test in each service fails if the SQLAlchemy models and the migrated schema disagree.
Black-box API suites check the running system end to end through the gateway (`make blackbox`,
[tests/blackbox](tests/blackbox/README.md)); they run in CI against the Docker stack too.
See [docs/testing.md](docs/testing.md).

GitHub Actions ([.github/workflows](.github/workflows)):

- **Per service** (every PR, pushes to `develop`/`main`): Postgres 15 + Flyway, then ruff, pylint and pytest with coverage.
- **eco_common**: shared-library tests, with Redis for the rate limiter.
- **Flyway migrations**: each service's migrations on an empty database, `validate`, then a re-run that must be a no-op.

---

## Working with AI coding agents

The repo is set up for Claude Code and other agents:

- [`CLAUDE.md`](CLAUDE.md): project rules, commands and gotchas, loaded automatically by Claude Code.
  [`AGENTS.md`](AGENTS.md) points other tools to the same rules.
- A `CLAUDE.md` in each service with that service's key files and rules.
- `.claude/settings.json` pre-approves safe commands (tests, lint, git read-only) and blocks
  reading secrets (`.env`, private keys).
- Slash commands: `/check [service]` (lint + test), `/new-endpoint`, `/new-migration`.
- [docs/known-issues.md](docs/known-issues.md) keeps agents from "fixing" known problems blindly,
  and [docs/adr/](docs/adr/) records the decisions they shouldn't silently reverse.

---

## Roadmap

The full plan is in [docs/roadmap.md](docs/roadmap.md). In short:

0. **Groundwork:** no lost activities (outbox, consumer retries), versioned API, monitoring, staging
1. **Shared impact:** real-world impact per activity, "together" counters, "others like you", cheers, privacy settings
2. **Backend for the apps:** email verification, Google/Apple sign-in, account deletion and export
3. **Web and mobile apps:** one Expo codebase for iOS, Android and web
4. **Belonging:** circles, shared challenges, local view, forgiving streaks, notifications
5. **Organisations:** circles, challenges and impact reports for companies, schools and cities
6. **AI (later):** logging assistant, personal encouragement, moderation

---

## Contributing

Branch from `develop`, follow [docs/conventions.md](docs/conventions.md), and run lint and tests before
opening a PR. Details in [CONTRIBUTING.md](CONTRIBUTING.md).
