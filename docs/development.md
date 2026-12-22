# Local development

## Prerequisites

- Python **3.13** (`pyenv install 3.13` works well)
- Poetry **2.x** (`pipx install poetry`; CI pins 2.4.3, and the lock files need 2.x)
- Docker (for Postgres, Redis, RabbitMQ, MailHog)
- Optional: `make`, `pre-commit`, VS Code REST Client (for the `.http` files)

## First-time setup

```bash
make install-all                 # poetry install --with dev in every service
make deps-up                     # Redis :6379, RabbitMQ :5672 (UI :15672), MailHog :1025 (UI :8025)
pre-commit install               # optional, runs ruff/black/hygiene checks on commit
```

Each service needs its own PostgreSQL database. The `config.yml` defaults expect a Postgres on
`localhost:5432` with:

| Service | Database | User / password (dev only) |
| --- | --- | --- |
| auth-service | `auth_service_db` | `auth_user1` / `Auth123` (see `services/auth-service/init.sql`) |
| activity-service | `activity_service_db` | `activity_user` / `activity_pass` |
| leaderboard-service | `leaderboard` | `leaderboard_user` / `leaderboard_pass` |

Then apply migrations and bootstrap the super admin:

```bash
make migrate SERVICE=auth-service
make migrate SERVICE=activity-service
make migrate SERVICE=leaderboard-service
cd services/auth-service && CONFIG_FILE=config.yml poetry run python -c "from app.bootstrap import bootstrap; bootstrap()"
```

### JWT keys

auth-service signs tokens with `services/auth-service/keys/private.pem`; leaderboard-service
verifies them with a copy of the public key at `services/leaderboard-service/keys/public.pem`.
`make keys` generates a fresh pair and copies the public key (it refuses to overwrite existing keys).

## Running

```bash
make run SERVICE=auth-service         # :8000
make run SERVICE=activity-service     # :8004
make run SERVICE=leaderboard-service  # :8005
make run SERVICE=api-gateway          # :8080
```

Interactive API docs are at `http://localhost:<port>/docs`.
`services/test.http` walks through a full user journey across services; each service also has its own `test.http`.

## Docker Compose

- `docker-compose.deps.yml`: infrastructure only (Redis, RabbitMQ, MailHog). Works today.
- `docker-compose.yml`: the full stack. **Not runnable yet** (missing Dockerfiles and `.env`, port
  mismatches); see [known-issues.md](known-issues.md).
- `services/activity-service/docker-compose.yml`: activity-service + its own Postgres, standalone.
