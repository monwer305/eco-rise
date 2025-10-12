# 🏆 Leaderboard Service

Aggregates EcoRise user points and exposes leaderboard APIs for client applications. Receives score updates from the Activity Service while relying on the Auth Service for JWT validation.

## Features
- Cumulative + monthly point tracking per user.
- Global and monthly leaderboard endpoints with optional Redis caching.
- Per-user rank lookup.
- Internal HTTP endpoint to increment scores when operating in synchronous mode.
- Optional RabbitMQ consumer for `activity.completed` events.
- Admin-triggered full rebuilds and snapshot persistence.
- Async SQLAlchemy with PostgreSQL, optional Redis caching, and shared `eco_common` utilities.

## Getting Started

### 1. Install dependencies
```bash
cd services/leaderboard-service
poetry install
```

### 2. Configuration
Update `config.yml` (or set `CONFIG_FILE` env var). Key settings:
```yaml
DATABASE_URL: "postgresql+psycopg://eco:eco123@localhost:5432/leaderboard"
REDIS_URL: null                        # optional cache
AUTH_PUBLIC_KEY_PATH: "./keys/public.pem"
INTERNAL_SECRET: "change-me"
CACHE_TTL_SECONDS: 60
LEADERBOARD_PAGE_SIZE: 50
RABBITMQ_URL: null
RABBITMQ_EXCHANGE: "eco.events"
RABBITMQ_QUEUE: "leaderboard_queue"
RABBITMQ_ROUTING_KEY: "activity.completed"
```

### 3. Apply migrations
```bash
CONFIG_FILE=config.yml poetry run alembic upgrade head
```

### 4. Run the service
```bash
CONFIG_FILE=config.yml poetry run uvicorn app.main:app --host 0.0.0.0 --port 8005 --reload
```

## API Overview
| Method | Path | Description | Auth |
| --- | --- | --- | --- |
| GET | `/health` | Liveness probe | Public |
| GET | `/leaderboard/global` | Global leaderboard (total points) | Public |
| GET | `/leaderboard/monthly` | Monthly leaderboard | Public |
| GET | `/leaderboard/me` | Current user rank + stats | Bearer |
| POST | `/internal/leaderboard/update` | Increment user score (HTTP mode) | Internal secret |
| POST | `/admin/leaderboard/recalculate` | Rebuild leaderboard caches | `super_admin` |

### RabbitMQ Mode
- When `RABBITMQ_URL` is set the service connects to the declared exchange/queue and consumes `activity.completed` events.
- Successful messages update user scores and trigger cache refreshes automatically.
- The HTTP endpoint remains available for testing/fallback when running in hybrid environments.

## Tech Stack
- FastAPI, SQLAlchemy 2.x (async), Alembic, PostgreSQL
- Redis (optional), python-jose for JWT verification
- Shared `eco_common` modules for logging/config/rate limiting
- Tested with `pytest` / `pytest-asyncio`

## Future Enhancements
- Organisation-scoped leaderboards
- Seasonal resets and analytics snapshots
- WebSocket feeds and badge triggers
