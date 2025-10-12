# 🌱 Activity Service

FastAPI microservice responsible for cataloguing positive environmental activities, accepting user submissions, and propagating earned points to the leaderboard domain.

## Features
- JWT-protected APIs backed by the Auth Service
- Activity catalogue CRUD for admins
- User submissions with optional proof URLs and duplicate protection
- Audit log of review decisions and leaderboard point awards
- Async SQLAlchemy + Alembic migrations targeting PostgreSQL
- Basic in-process rate limiting for spam protection
- Structured logging aligned with the Auth Service configuration

## Getting Started
### 1. Install dependencies
```bash
cd services/activity-service
poetry install
```

### 2. Provide configuration
Copy `config.yml` (or point `CONFIG_FILE` env var at an alternate YAML). Example:
```yaml
ENVIRONMENT: "local"
DEBUG: true
DATABASE_URL: "postgresql+psycopg://activity_user:activity_pass@db:5432/activity_service_db"
AUTH_SERVICE_URL: "http://auth-service:8000"
LEADERBOARD_SERVICE_URL: "http://leaderboard-service:8000"
RATE_LIMIT_SUBMISSION_PER_MINUTE: 1
RATE_LIMIT_SUBMISSION_WINDOW_SECONDS: 60
RATE_LIMIT_REDIS_URL: #"redis://redis:6379/0"  # optional; omit or null for in-process limiting
RABBITMQ_URL: null                      # optional; enables async publishing when set
RABBITMQ_EXCHANGE: "eco.events"
RABBITMQ_ROUTING_KEY: "activity.completed"
REQUEST_TIMEOUT_SECONDS: 10.0
```

### 3. Run database migrations
```bash
CONFIG_FILE=config.yml poetry run alembic upgrade head
```

### 4. Start the API
```bash
CONFIG_FILE=config.yml poetry run uvicorn app.main:app --host 0.0.0.0 --port 8004 --reload
```
The service exposes a health endpoint at `GET /health` and the activity API under `/activities`. Obtain access tokens from the Auth Service (`/auth/login`) and reuse them here for user/admin calls.

## Project Structure
```
app/
  api/           # FastAPI routers
  core/          # security utilities
  config_utils.py # ConfigMapper loading YAML
  logging_config.py # Shared logging setup
  db/            # SQLAlchemy session helpers
  models/        # ORM models (Activity, UserActivity, ActivityLog)
  schemas/       # Pydantic request/response models
  services/      # HTTP clients for Auth & Leaderboard
  utils/         # Shared helpers (rate limiting, proof URL validation)
```

## Development Scripts
- `poetry run pytest` – execute tests
- `poetry run alembic revision --autogenerate -m "<message>"` – create a new migration
- `poetry run alembic downgrade base` – rollback all migrations (dev only)

## API Overview
| Method | Path | Description | Auth |
| ------ | ---- | ----------- | ---- |
| GET    | `/activities/` | List active catalogue entries | Public |
| GET    | `/activities/{id}` | Fetch activity details | Public |
| POST   | `/activities/` | Create activity | Admin |
| PUT    | `/activities/{id}` | Update activity | Admin |
| PATCH  | `/activities/{id}/activate` | Toggle activity state | Admin |
| DELETE | `/activities/{id}` | Delete activity | Admin |
| POST   | `/activities/log` | Log a completed activity | User JWT |
| GET    | `/activities/my` | List current user activity logs | User JWT |
| GET    | `/activities/my/stats` | Aggregate user stats (`total_points`, `total_logs`) | User JWT |
| GET    | `/activities/submissions` | Review logged activities (supports `limit`, `offset`, `user_id`, `activity_id` filters) | Admin |

## Future Enhancements
- Externalised rate limiting (Redis) and request tracing
- Event-driven leaderboard updates via message broker
- Rich analytics (streaks, badges, sustainability impact estimations)
- Notification hooks for new activity logs or leaderboard awards

## License
MIT – reuse and adapt within the EcoRise ecosystem.
