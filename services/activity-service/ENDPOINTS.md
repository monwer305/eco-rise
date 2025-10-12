# Activity Service – Endpoint Guide

Base URL (dev): `http://127.0.0.1:8004`

Auth service access tokens are required for user/admin operations. All endpoints return JSON.

---

## Public Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Service liveness check |
| `GET` | `/activities/` | List all active activities |
| `GET` | `/activities/{id}` | Retrieve single activity details |

### `GET /activities/`
- Optional query params not currently exposed—returns all rows marked `is_active = true`.
- Response (array):
  ```json
  [
    {
      "id": "UUID",
      "title": "...",
      "description": "...",
      "category": "CLEANUP",
      "points": 50,
      "image_url": "https://...",
      "is_active": true,
      "created_at": "...",
      "updated_at": "..."
    }
  ]
  ```

---

## Admin Endpoints

Bearer token from `org_admin` or `super_admin` is required.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/activities/` | Create new activity |
| `PUT` | `/activities/{id}` | Update existing activity |
| `PATCH` | `/activities/{id}/activate` | Toggle active status |
| `DELETE` | `/activities/{id}` | Delete activity |
| `GET` | `/activities/submissions` | Review logged activities with filters |

### `POST /activities/`
```json
{
  "title": "Plant a Tree",
  "description": "Plant a tree in your community",
  "category": "CLEANUP",
  "points": 50,
  "image_url": "https://example.com/tree.jpg"
}
```
- **201 Created** – returns activity record (without `created_by`/`updated_by` fields).

### `GET /activities/submissions`
- Query params:
  - `limit` (1–200, default 50)
  - `offset` (default 0)
  - `user_id` (filter)
  - `activity_id` (filter)
- Response includes `X-Total-Count` header with total records matching filters.
- Body: array of user activity logs ordered by `created_at DESC`.

---

## User Endpoints

Require bearer token for the end user.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/activities/log` | Log completion of an activity |
| `GET` | `/activities/my` | List user’s activity logs |
| `GET` | `/activities/my/stats` | Summary statistics (`total_points`, `total_logs`) |

### `POST /activities/log`
```json
{
  "activity_id": "UUID",
  "proof_url": "https://example.com/proof.jpg",
  "notes": "Planted on Saturday"
}
```
- **201 Created**
  ```json
  {
    "id": "UUID",
    "user_id": "UUID",
    "activity_id": "UUID",
    "earned_points": 50,
    "proof_url": "https://example.com/proof.jpg",
    "notes": "Planted on Saturday",
    "created_at": "2025-10-11T22:40:58.455768"
  }
  ```
- Duplicate submissions (same `user_id` and `activity_id`) -> `409 Conflict`.
- On success, a background task attempts to notify the leaderboard service; failures are logged but do not block the response.

### `GET /activities/my`
- Returns array of logs belonging to the current user (ordered by newest first).

### `GET /activities/my/stats`
- Response:
  ```json
  {
    "total_points": 150,
    "total_logs": 3
  }
  ```

---

## Rate Limiting
- Submission logging (`POST /activities/log`) applies a sliding-window limiter keyed by `<user_id>:<client_ip>`.
- Configurable via:
  - `RATE_LIMIT_SUBMISSION_PER_MINUTE`
  - `RATE_LIMIT_SUBMISSION_WINDOW_SECONDS`
  - `RATE_LIMIT_REDIS_URL` (switches to Redis-backed limiter; leave unset for in-process).

---

## Integration Notes
- Activity service depends on Auth service for token verification and uses the same RS256 trust chain.
- Leaderboard notifications use `httpx.AsyncClient` to call the configured `LEADERBOARD_SERVICE_URL`.
- Logging and configuration share the `eco_common` utilities, ensuring consistent structured logs and sensitive-field redaction.

---

## Typical Usage Flow
1. **Admin** creates one or more activities via `/activities/`.
2. **End user** logs in through auth service, then hits `/activities/log` to record completions.
3. Users retrieve personal history (`/activities/my`) or stats (`/activities/my/stats`).
4. Admin reviews logs via `/activities/submissions`, applying filters/pagination as needed.
5. Leaderboard service (future) consumes award notifications emitted through the background task.
