# 🏆 Community Service – Full Design Document

**Service name**: `community-service`  
**Purpose**: Maintain and expose user (and future organisation) rankings based on points awarded by the Activity Service.  
**Base URL (dev)**: `http://127.0.0.1:8005`

---

## 1. Overview
The Community Service aggregates point totals, ranks users, and exposes read-only leaderboard views for client applications. It ingests point updates from the Activity Service (service-to-service) and caches high-demand leaderboard data for rapid retrieval.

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
| `RABBITMQ_ROUTING_KEY` | Legacy routing key to bind (`activity.logged` is always bound too, ADR 0010) | `activity.completed` |

---

## 4. Data Model (PostgreSQL)

### `user_scores`
Tracks cumulative and monthly totals per user.

| Column | Type | Constraints |
| --- | --- | --- |
| `user_id` | UUID | Primary key |
| `total_points` | INT | `NOT NULL DEFAULT 0` |
| `monthly_points` | INT | `NOT NULL DEFAULT 0`; points earned in `monthly_period` |
| `monthly_period` | DATE | `NOT NULL`; first day of the month `monthly_points` belongs to |
| `last_updated` | TIMESTAMPTZ | `NOT NULL DEFAULT NOW()` |

`CHECK (total_points >= 0 AND monthly_points >= 0)`. Indexes: `total_points`,
`(monthly_period, monthly_points)`.

### `score_events`
One row per applied award; the idempotency key and audit trail.

| Column | Type | Constraints |
| --- | --- | --- |
| `event_id` | UUID | Primary key (the activity submission id) |
| `user_id` | UUID | `NOT NULL`, indexed |
| `points` | INT | `NOT NULL`, `CHECK (points > 0)` |
| `source` | VARCHAR(64) | e.g. `activity` |
| `occurred_at` | TIMESTAMPTZ | when the activity happened; decides the month |
| `received_at` | TIMESTAMPTZ | `DEFAULT NOW()` |

### `leaderboard_snapshots`
Stores cached top-N results for auditing/analytics.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | Primary key |
| `period_start` | DATE | Snapshot start |
| `period_end` | DATE | Snapshot end |
| `snapshot_type` | VARCHAR | e.g. `global`, `monthly` |
| `data` | JSONB | Array of `{user_id, points, rank}` |
| `created_at` | TIMESTAMPTZ | Insertion timestamp |

### `circles` and `circle_members`
Small private groups ([ADR 0013](../../docs/adr/0013-circles-and-shared-challenges.md)); members
cascade with their circle, a partial unique index allows one owner, and `circle_members.id` is the
only reference to a member that leaves the service. Creating one looks up the caller's name first,
then takes their lock, checks the tombstone and the limits, and inserts.
An invite is the hash and expiry on `circles`; joining finds the circle by hash, locks it, then checks
the hash, the expiry and the limits again, as any of them may have changed while it waited.
Leaving, renaming and closing also take the person's lock, then the circle's, and read the role under it.
`circle_removals`, `user_blocks` and member `circle_reports` rows are written under the circle's lock while the person is still
a member. Account deletion clears removals after taking each circle's lock, and blocks and
reports after the last one, so one made at the same moment can't outlive the account.

`circles.counting_since` says whether logs count: `app/circles/counting.py` sets it to the next local
midnight at three members or a pair that agreed, and clears it, with the `circle_week_totals`
and `circle_challenge_totals` rows not shown yet, when neither holds. It runs after every change of members or agreement, under the circle's lock.
A new score event that says when it was done (`done_at`, only in the v1 envelope) adds one to each of
the person's circles that may count it (`count_log`), with `CIRCLES_ENABLED` on: it locks them
`FOR SHARE` in id order, then reads the memberships and the date again. This comes before the shared
counters, so waiting for a circle whose members are changing holds up nobody else.
A challenge (`circle_challenges`) is created and cancelled under the circle's lock, which also makes
"one that isn't over per circle" exact: that depends on the time, so no index can say it. The
activity is looked up before any lock, and the ownership read again under it.
The same `count_log` then adds the log and its impact to each circle's challenge for that activity
(done within its days, arrived by 48 hours after). All week rows come first, then all challenge rows,
both in circle order: two people's logs take shared rows in one order, so they can't deadlock.
`app/circles/numbers.py` decides what one member sees of the rows, from a single statement, so that
the numbers, the member count and `counting_since` belong together. The challenges
(`app/circles/challenge_numbers.py`) come in that statement too, as one JSON column: read apart, a
total from after someone joined could meet a membership from before.

The schema is defined by the Flyway migrations in `db/migrations/`; this section describes it.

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
| `POST` | `/internal/leaderboard/update` | Apply one score event |
| `DELETE` | `/internal/users/{user_id}` | Delete a deleted account's data (ADR 0007): 204, idempotent |

- Authentication: header `X-Internal-Secret` (constant-time comparison).
- Payload:
  ```json
  { "event_id": "UUID", "user_id": "UUID", "points": 50,
    "occurred_at": "2026-12-22T12:00:00Z", "source": "activity" }
  ```
  `event_id` is required (the activity submission id); `occurred_at` and `source` are optional.
- Behaviour (one transaction, see [ADR 0004](../../docs/adr/0004-idempotent-score-ledger.md)):
  - Insert the event into `score_events`; if `event_id` already exists, stop: `200 OK`,
    `applied: false`, current totals unchanged.
  - Otherwise upsert `user_scores` in one statement: add to `total_points`; add to
    `monthly_points` if the event is in the row's `monthly_period`, restart it if the event is
    in a newer month, leave it alone for a late event from an older month.
  - Invalidate the cache in the background. Response `201 Created`, `applied: true`, new totals.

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
- Monthly ranks swap `total_points` for `monthly_points` and only include rows whose
  `monthly_period` is the current month, so nobody needs to reset anything at month end.
- Redis cache keys: `leaderboard:global`, `leaderboard:monthly:<YYYY-MM-01>` storing top-N results (expires per `CACHE_TTL_SECONDS`; invalidated after each applied event). While Redis is away
  or slow, boards are read from the database; a missed invalidation is stale for one TTL at most.

### RabbitMQ Integration
- When `RABBITMQ_URL` is supplied the service declares/consumes:
  - Exchange `RABBITMQ_EXCHANGE` (topic).
  - Queue `RABBITMQ_QUEUE` bound with routing key `RABBITMQ_ROUTING_KEY`.
- Expected message:
  ```json
  {
    "event": "activity.completed",
    "event_id": "UUID",
    "user_id": "UUID",
    "activity_id": "UUID",
    "points": 50,
    "timestamp": "2025-10-11T23:15:03Z"
  }
  ```
- Handler behaviour: parse payload, invoke `process_score_update` (idempotent on `event_id`), ack.
  Malformed messages are rejected straight to the dead-letter queue; a processing error is
  requeued once, then dead-lettered (`<exchange>.dlx` → `<queue>.dead`). Messages without
  `event_id` (older producers) get a deterministic UUIDv5 from their content.
- If `RABBITMQ_URL` is unset the consumer is not started and the HTTP ingestion endpoint remains active.

---

## 7. Background Jobs
- Cache invalidation – after each applied event, the global and current-month keys are deleted.
- `refresh_leaderboard_cache(snapshot=True)` – run by `POST /admin/leaderboard/recalculate`:
  query the top-N global/monthly leaders, write them to Redis, persist a snapshot to
  `leaderboard_snapshots`.
- No monthly reset job is needed: `monthly_period` makes the monthly count restart on the
  first event of a new month.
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
2. Activity Service issues `POST /internal/leaderboard/update` with `{event_id, user_id, points, occurred_at}`.
3. Community Service records the event once and updates scores; the cache is invalidated.

### RabbitMQ mode
1. Activity Service publishes `activity.completed` event.
2. RabbitMQ routes the message to the configured queue.
3. Leaderboard consumer applies the event exactly as the HTTP endpoint does (duplicates are
   acknowledged and ignored). A failing message is retried once, then dead-lettered to
   `leaderboard_queue.dead`.

### Frontend queries
- `/leaderboard/me` for personal rank.
- `/leaderboard/global` or `/leaderboard/monthly` for public leaderboards.

---

## 10. Deployment Example (Docker Compose)
```yaml
services:
  community-service:
    build: .
    container_name: community-service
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
| ORM | SQLAlchemy (async); Flyway SQL migrations |
| DB | PostgreSQL |
| Cache | Redis (optional) |
| Message bus | RabbitMQ (optional via `aio-pika`) |
| HTTP client | `httpx` |
| Auth | RS256 JWT verification via Auth Service |
| Background tasks | FastAPI background tasks (Celery/RQ optional in future) |

---

Document maintained to keep architecture and endpoints aligned with implementation. Update alongside schema or contract changes.
