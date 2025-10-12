# 🏆 Leaderboard Service – Full Design Document

**Service name**: `leaderboard-service`  
**Purpose**: Maintain and expose user (and future organisation) rankings based on points awarded by the Activity Service.  
**Base URL (dev)**: `http://127.0.0.1:8005`

---

## 1. Overview
The Leaderboard Service aggregates point totals, ranks users, and exposes read-only leaderboard views for client applications. It ingests point updates from the Activity Service (service-to-service) and caches high-demand leaderboard data for rapid retrieval.

**MVP goals**
- Persist cumulative and monthly point totals per user.
- Expose global and per-user leaderboard data.
- Handle score updates asynchronously (background cache refresh).
- Cache top *N* leaderboard results to reduce repeated queries.

---

## 2. Dependencies
- **Auth Service** – JWT verification via shared RS256 public key.
- **Activity Service** – source of `points earned` events.
- **PostgreSQL** – primary datastore for score records.
- **Redis (optional)** – leaderboard cache for top-N results.
- **eco_common** – shared logging, configuration, and rate-limit utilities.

---

## 3. Environment Variables
| Key | Description | Example |
| --- | --- | --- |
| `DATABASE_URL` | PostgreSQL connection string | `postgresql+psycopg://user:pass@db:5432/leaderboard` |
| `REDIS_URL` | Optional cache backend | `redis://localhost:6379/0` |
| `AUTH_PUBLIC_KEY_PATH` | Path to RSA public key for JWT validation | `/run/secrets/public.pem` |
| `CACHE_TTL_SECONDS` | TTL for cached leaderboard entries | `60` |
| `LEADERBOARD_PAGE_SIZE` | Default pagination size | `50` |
| `RABBITMQ_URL` | Connection URL; if unset, MQ mode is disabled | `amqp://guest:guest@rabbitmq:5672/` |
| `RABBITMQ_EXCHANGE` | Topic exchange name | `eco.events` |
| `RABBITMQ_QUEUE` | Queue name | `leaderboard_queue` |
| `RABBITMQ_ROUTING_KEY` | Routing key to bind | `activity.completed` |

---

## 4. Data Model (PostgreSQL)

### `user_scores`
Tracks cumulative and monthly totals per user.

| Column | Type | Constraints |
| --- | --- | --- |
| `user_id` | UUID | Primary key |
| `total_points` | INT | `NOT NULL DEFAULT 0` |
| `monthly_points` | INT | `NOT NULL DEFAULT 0` |
| `last_updated` | TIMESTAMP | `NOT NULL DEFAULT NOW()` |

### `leaderboard_snapshots`
Stores cached top-N results for auditing/analytics.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | Primary key |
| `period_start` | DATE | Snapshot start |
| `period_end` | DATE | Snapshot end |
| `snapshot_type` | VARCHAR | e.g. `global`, `monthly` |
| `data` | JSONB | Array of `{user_id, points, rank}` |
| `created_at` | TIMESTAMP | Insertion timestamp |

Indexes should support ordering by `total_points`, `monthly_points`, and filtering by `user_id`.

---

## 5. API Design

All endpoints emit JSON. Bearer tokens required unless marked public.

### 🔹 Public Endpoints
| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Service liveness |
| `GET` | `/leaderboard/global` | Global leaderboard (total points) |
| `GET` | `/leaderboard/monthly` | Current month leaderboard |

#### `GET /leaderboard/global`
Query parameters:
- `limit` (default `50`)
- `offset` (default `0`)

Response:
```json
[
  {
    "rank": 1,
    "user_id": "UUID",
    "total_points": 1200,
    "monthly_points": 400
  }
]
```

#### `GET /leaderboard/monthly`
Same shape as `/leaderboard/global`, ordered by `monthly_points DESC`.

### 🔹 User Endpoints (Bearer token required)
| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/leaderboard/me` | Current user’s rank and stats |

#### `GET /leaderboard/me`
Uses `sub` claim from JWT.
```json
{
  "user_id": "UUID",
  "rank_global": 12,
  "rank_monthly": 5,
  "total_points": 1450,
  "monthly_points": 300
}
```

### 🔹 Internal Service Endpoint
| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/internal/leaderboard/update` | Increment a user’s scores |

- Authentication: header `X-Internal-Secret`.
- Payload:
  ```json
  { "user_id": "UUID", "points": 50 }
  ```
- Behaviour:
  - Insert or update `user_scores` row.
  - Increment `total_points` and `monthly_points`.
  - Update `last_updated`.
  - Queue background cache refresh.
  - Response `201 Created` with new totals.

### 🔹 Admin Endpoint
| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/admin/leaderboard/recalculate` | Rebuild ranks and caches |

- Requires `super_admin` role.
- Triggers background rebuild (no blocking work).
- Response: `{ "status": "rebuild started" }`.

---

## 6. Ranking Logic
- Global ranks derived from:
  ```sql
  SELECT user_id,
         total_points,
         RANK() OVER (ORDER BY total_points DESC) AS rank_global
  FROM user_scores;
  ```
- Monthly ranks swap `total_points` for `monthly_points`.
- Redis cache keys: `leaderboard:global`, `leaderboard:monthly` storing top-N results (expires per `CACHE_TTL_SECONDS`).

### RabbitMQ Integration
- When `RABBITMQ_URL` is supplied the service declares/consumes:
  - Exchange `RABBITMQ_EXCHANGE` (topic).
  - Queue `RABBITMQ_QUEUE` bound with routing key `RABBITMQ_ROUTING_KEY`.
- Expected message:
  ```json
  {
    "event": "activity.completed",
    "user_id": "UUID",
    "activity_id": "UUID",
    "points": 50,
    "timestamp": "2025-10-11T23:15:03Z"
  }
  ```
- Handler behaviour: parse payload, invoke `process_score_update`, refresh caches, ack message. Parsing errors are logged and message is acknowledged (broker-level DLQ/requeue policy may supplement if needed).
- If `RABBITMQ_URL` is unset the consumer is not started and the HTTP ingestion endpoint remains active.

---

## 7. Background Jobs
- `refresh_cache()` – triggered after updates and periodically:
  1. Query top-N global/monthly leaders.
  2. Write to Redis.
  3. Persist snapshot to `leaderboard_snapshots`.
- `reset_monthly_points()` – future scheduled job resetting monthly totals at period boundaries.
- `consume_activity_events()` – long-running RabbitMQ task when MQ mode enabled.
- Implementation can start with FastAPI background tasks; migrate to Celery/RQ if throughput demands.

---

## 8. Error Handling
| Code | Meaning |
| --- | --- |
| `400` | Invalid payload |
| `401` | Missing/invalid authentication |
| `403` | Forbidden (admin or internal access only) |
| `404` | Resource not found |
| `500` | Unexpected server or database error |

Errors should remain generic, logging provides diagnostic detail.

---

## 9. Integration Flow
### HTTP mode
1. User completes an activity.
2. Activity Service issues `POST /internal/leaderboard/update` with `{user_id, points}`.
3. Leaderboard Service updates scores and refreshes cache snapshots.

### RabbitMQ mode
1. Activity Service publishes `activity.completed` event.
2. RabbitMQ routes the message to the configured queue.
3. Leaderboard consumer processes the message, updates scores, refreshes cache snapshots.

### Frontend queries
- `/leaderboard/me` for personal rank.
- `/leaderboard/global` or `/leaderboard/monthly` for public leaderboards.

---

## 10. Deployment Example (Docker Compose)
```yaml
services:
  leaderboard-service:
    build: .
    container_name: leaderboard-service
    ports:
      - "8005:8005"
    env_file:
      - .env
    depends_on:
      - db
      - redis
      - rabbitmq

  db:
    image: postgres:15
    environment:
      POSTGRES_DB: leaderboard
      POSTGRES_USER: eco
      POSTGRES_PASSWORD: eco123

  redis:
    image: redis:7

  rabbitmq:
    image: rabbitmq:3-management
    ports:
      - "5672:5672"
      - "15672:15672"
```

---

## 11. Future Extensions
| Feature | Description |
| --- | --- |
| Organisation leaderboards | Rankings scoped by `org_id` |
| Seasonal leaderboards | Monthly/quarterly resets and archives |
| Badge triggers | Emit events to Rewards Service |
| WebSocket feeds | Real-time rank updates |
| Analytics hooks | Aggregate sustainability impact metrics |

---

## 12. Tech Stack Summary
| Layer | Choice |
| --- | --- |
| Language | Python 3.11+ |
| Framework | FastAPI |
| ORM | SQLAlchemy (async) + Alembic |
| DB | PostgreSQL |
| Cache | Redis (optional) |
| Message bus | RabbitMQ (optional via `aio-pika`) |
| HTTP client | `httpx` |
| Auth | RS256 JWT verification via Auth Service |
| Background tasks | FastAPI background tasks (Celery/RQ optional in future) |

---

Document maintained to keep architecture and endpoints aligned with implementation. Update alongside schema or contract changes.
