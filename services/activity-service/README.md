# 🌱 Activity Service

FastAPI microservice responsible for cataloguing positive environmental activities, accepting user submissions, and propagating earned points to the leaderboard domain.

## Features
- JWT-protected APIs backed by the Auth Service
- Activity catalogue CRUD for admins, including configurable submission schemas
- User submissions with optional proof URLs and dynamic, rule-based scoring
- Audit log of review decisions and leaderboard point awards
- Async SQLAlchemy on PostgreSQL, schema managed by Flyway (`db/migrations/`)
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
DATABASE_URL: "postgresql+psycopg://activity_user:activity_pass@db:5432/activity_service_db"
AUTH_SERVICE_URL: "http://auth-service:8000"
LEADERBOARD_SERVICE_URL: "http://community-service:8000"
RATE_LIMIT_SUBMISSION_PER_MINUTE: 1
RATE_LIMIT_SUBMISSION_WINDOW_SECONDS: 60
RATE_LIMIT_REDIS_URL: #"redis://redis:6379/0"  # optional; null, or Redis away: counted per process
RABBITMQ_URL: null                      # optional; enables async publishing when set
RABBITMQ_EXCHANGE: "eco.events"
RABBITMQ_ROUTING_KEY: "activity.logged"
REQUEST_TIMEOUT_SECONDS: 10.0
```

### 3. Run database migrations
```bash
make deps-up && make migrate SERVICE=activity-service   # from the repo root
```

### 4. Start the API
```bash
CONFIG_FILE=config.yml poetry run uvicorn app.main:app --host 0.0.0.0 --port 8004 --reload
```
The service exposes a health endpoint at `GET /health` and the activity API under `/activities`. Obtain access tokens from the Auth Service (`/auth/login`) and reuse them here for user/admin calls.

### Dynamic activity templates

- When creating or updating an activity, admins can provide:
  - `metadata_schema`: a JSON schema describing the custom attributes each submission must include (for example, number of trees planted, a geo location, etc.).
  - `scoring_rule`: a rule that determines how `earned_points` are calculated. Supported rule types:
    - `{"type": "fixed", "points": 25}` — override the static `points` value.
    - `{"type": "linear", "field": "distance_km", "multiplier": 5, "offset": 0}` — multiply a numeric attribute and optionally cap with `min_points` / `max_points`.
    - `{"type": "formula", "expression": "min(trees_planted * 20, 200)"}` — arithmetic on submission attributes and `default_points`, with `min`, `max`, `round`, `abs`, comparisons and `a if cond else b`. Anything else (attribute access, other calls, huge powers) is rejected with 422 when the activity is saved.
    - `{"type": "jsonata", "expression": "default_points + (attendees * 5)", "default": 50}` — run a [JSONata](https://jsonata.org/) expression against the submission metadata. Every metadata field is addressable directly (e.g. `attendees`) and also under `metadata`, while `default_points` exposes the activity's base score. If the expression yields `null`, the optional `default` (or the activity's base points) is used.
  - `impact`: what one log is worth per metric (see `ENDPOINTS.md`). Trees are whole: `trees` must be a whole number fixed per log, never fractional or per attribute (422 on save).
  - `noun`: what its logs are called when counted, `{"one": "bike ride", "many": "bike rides"}` (see `ENDPOINTS.md`).
- Submissions must include an `attributes` object that satisfies the activity schema. Validation errors are returned with `422` responses.
- Calculated points (never negative) are persisted per submission and forwarded to the leaderboard service with `event_id` = the submission id, so a re-send can't count twice.
- A log may say how long ago it was done (`done_seconds_ago`, at most 35 days); it's stored as `done_at` (null when unknown) and sent with the event. Limits, points and daily counters use the time the log was accepted.
- Users may log the same activity repeatedly, limited by `RATE_LIMIT_SUBMISSION_PER_MINUTE`: 429 with `Retry-After`. It's counted in Redis while that answers, else per process, so an outage can give someone a second allowance but never fails a log.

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
- `make test SERVICE=activity-service` – rebuild the test database with Flyway and run the tests
- New migration: add `db/migrations/V<n>__<description>.sql` and update the model (see `docs/development.md`)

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
| GET    | `/activities/my/milestones` | What the caller's logs reached (logs, weeks taken part, impact) and on which day (ADR 0014) | User JWT |
| GET    | `/activities/my/export` | Every log of the caller's with all fields, plus stats and favourites (data export) | User JWT |
| GET, PUT | `/activities/my/favourites` | The caller's favourite activities in order (PUT replaces: max 12, active ones only) | User JWT |
| DELETE | `/internal/users/{id}` | Delete a deleted account's logs, favourites and unsent awards, and tombstone the id (auth-service's outbox) | Internal secret |
| GET    | `/activities/submissions` | Review logged activities (supports `limit`, `offset`, `user_id`, `activity_id` filters) | `super_admin` |

## Future Enhancements
- Externalised rate limiting (Redis) and request tracing
- Event-driven leaderboard updates via message broker
- Rich analytics (sustainability impact estimations)
- Notification hooks for new activity logs or leaderboard awards

## License
MIT – reuse and adapt within the EcoRise ecosystem.
