# Activity Service – Endpoint Guide

Base URL (dev): `http://127.0.0.1:8004`

Auth service access tokens are required for user/admin operations. All endpoints return JSON.
Lists return `{items, total, limit, offset}`; errors return `{"error": {"code", "message"}}`
(see `docs/conventions.md`). The catalogue (`GET /activities/`) is paged too, ordered by title.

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
      "noun": {"one": "bike ride", "many": "bike rides"},
      "is_active": true,
      "created_at": "...",
      "updated_at": "..."
    }
  ]
  ```

---

## Admin Endpoints

Bearer token from `org_admin` or `super_admin` is required, except `GET /activities/submissions`:
`super_admin` only, because it shows everyone's logs and notes (`org_admin` gets `403`).

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/activities/` | Create new activity |
| `PUT` | `/activities/{id}` | Update existing activity |
| `PATCH` | `/activities/{id}/activate` | Toggle active status |
| `DELETE` | `/activities/{id}` | Delete activity (`409` once anyone has logged it: deactivate it instead) |
| `GET` | `/activities/submissions` | Review logged activities with filters (`super_admin` only) |

### `POST /activities/`
```json
{
  "title": "Plant a Tree",
  "description": "Plant a tree in your community",
  "category": "CLEANUP",
  "points": 50,
  "image_url": "https://example.com/tree.jpg",
  "impact": {"trees": 1},
  "noun": {"one": "tree planting", "many": "tree plantings"}
}
```
- **201 Created** – returns activity record (without `created_by`/`updated_by` fields).
- `impact` (optional): what one log is worth in real units, per metric (`co2_kg`, `water_l`,
  `waste_kg`, `trees`). A number per log, or an amount per unit of a submitted attribute:
  `{"co2_kg": {"per": "distance_km", "amount": 0.21}}` (the attribute should be a required
  number in `metadata_schema`). `trees` is whole and fixed per log only (`{"trees": 1}`; a
  fraction or a per-attribute amount is a 422). A number or `amount` above 10000 is a 422
  (one log counts at most 10000 of a metric). Invalid definitions get a 422 that says what's wrong.
- `noun` (optional; words that show as blank are a 422): what its logs are called when counted, so the app can say "38 of 100 bike
  rides" (without one: "38 of 100 times"). Both words or `null`; lower case as in mid-sentence
  (stored as written, only trimmed), 1 to 40 characters, no line breaks, control or invisible
  characters, no other keys; anything else is a 422. It counts logs, not what a log measures.
  On update, leaving it out keeps it and `null` clears it (as for `impact` and the light limits).
- `metadata_schema` (optional): the JSON Schema subset logs are checked against: `type` (a
  single string: `string`, `number`, `integer`, `object`, `boolean`), `properties`, `required`
  (a list of names), `minimum`/`maximum` (numbers), `enum` (a list); other keys such as `title`
  or `unit` are kept and ignored. Anything else (a list `type` like `["number", "null"]`, a
  string `minimum`, more than 5 levels) is a **422** on create and update naming the place,
  e.g. `metadata_schema.properties.distance_km.type: must be one of ...`.

### `GET /activities/submissions`
- Query params:
  - `limit` (1–200, default 50)
  - `offset` (default 0)
  - `user_id` (filter)
  - `activity_id` (filter)
- Returns a page: `{items, total, limit, offset}` (`total` = records matching the filters).
- Body: array of user activity logs ordered by `created_at DESC`, without `done_at` (only the
  person sees that).

---

`points` must be 0 or more (`422` otherwise).

## User Endpoints

Require bearer token for the end user.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/activities/log` | Log completion of an activity |
| `GET` | `/activities/my` | List user’s activity logs |
| `GET` | `/activities/my/stats` | Summary statistics (`total_points`, `total_logs`, `impact`) |
| `GET` | `/activities/my/milestones` | What the caller's logs have reached, and when |
| `GET` | `/activities/my/export` | Everything kept about the caller (data export), not paginated |
| `GET`, `PUT` | `/activities/my/favourites` | The caller's favourite activities, in their order |

### `POST /activities/log`
```json
{
  "activity_id": "UUID",
  "proof_url": "https://example.com/proof.jpg",
  "notes": "Planted on Saturday",
  "done_seconds_ago": 5400
}
```
- **201 Created**
  ```json
  {
    "id": "UUID",
    "user_id": "UUID",
    "activity_id": "UUID",
    "earned_points": 50,
    "impact": {"trees": 1.0},
    "proof_url": "https://example.com/proof.jpg",
    "notes": "Planted on Saturday",
    "created_at": "2025-10-11T22:40:58.455768",
    "done_at": "2025-10-11T21:10:58.455768",
    "attributes": {},
    "today": {"day": "2025-10-11", "logs": 2, "impact": {"trees": 2.0}}
  }
  ```
- `notes`: up to 500 characters (**422** past that).
- `done_seconds_ago` (optional): how long before this request the activity was done, for a log
  that waited in the app's offline queue. A JSON integer from 0 to 3024000 (35 days); anything
  else (a string, float or boolean too) is a **422**. `done_at` = `created_at` minus that, so 0
  gives exactly `created_at`. Clients must leave it out when it is over 35 days or negative (a
  changed device clock): otherwise the log is refused with **422** on every retry. Absent or `null` means unknown: `done_at` is `null`, never "now".
  Only a record: limits, cooldowns, points and `today` go by `created_at`.
- `today`: the caller's own logs of this activity on the log's UTC day, this one included, and
  what they add up to. Read under the per-user lock, so it is exact at once; the gateway adds it
  to everyone else's counters for `together`. A replayed key returns the day as it is now.
- Logging the same activity again is allowed (each submission earns points), unless the
  activity sets a light limit (below).
- **Light limits** (optional per activity, set by admins): `daily_limit` (logs per person per
  UTC day, 1–1000) and `cooldown_seconds` (minimum gap between one person's logs, 0–604800).
  Past one, the log is refused with **429**, code `daily_limit_reached` or `cooldown_active`,
  a friendly `message` apps can show as is, and `Retry-After` (seconds). Nothing is saved.
- **`Idempotency-Key` header** (optional, recommended for apps): 1–255 printable characters
  without spaces, e.g. a UUID made once per log. A retry with the same key returns the first
  submission (same body, `201`, header `Idempotent-Replayed: true`) and counts nothing again,
  even if a limit has since been reached. The same key for a different request (activity,
  attributes, notes or proof) is **409** `idempotency_key_reused`; an unusable key is **400**
  `invalid_idempotency_key`. Keys are per user. `done_seconds_ago` isn't compared (it grows
  between retries): the first log's `done_at` is returned and kept.
- `impact` is computed from the activity's definition when logged and kept (later changes to
  the activity don't rewrite it). Metrics that come to 0 are left out; `null` when there's none.
- Every submission, 0 points included, is sent on to the shared counters with its activity and
  impact. Through the gateway, the response also has `together` (who else did it today, this log
  included).
- The award is saved in the `award_outbox` table together with the submission, then sent to the
  leaderboard right after the response and retried until delivered. Delivery problems never
  fail the submission, and no award is lost if RabbitMQ or the leaderboard is down.

### `GET /activities/my`
- Returns a page of the current user's logs, newest first: `{items, total, limit, offset}` (`limit` 1–200, default 50; `offset`).

### `GET /activities/my/stats`
- Response:
  ```json
  {
    "total_points": 150,
    "total_logs": 3,
    "impact": {"co2_kg": 3.15, "trees": 1.0}
  }
  ```

### `GET /activities/my/milestones`
- For the gateway's `GET /v1/me/milestones` (ADR 0014). Only the caller's own; no parameters.
  ```json
  {"weeks": {"total": 14},
   "personal": [{"kind": "impact", "metric": "co2_kg", "threshold": 50, "reached_on": "2026-11-03"},
                {"kind": "logs", "metric": null, "threshold": 100, "reached_on": "2026-11-03"}]}
  ```
- `weeks.total`: different weeks with a log, from Monday, UTC. It only grows; there is no streak.
- `personal`: everything reached, newest first (on one day in a fixed order), `[]` without logs. `kind`:
  `logs` (1, 10, 25, 50, 100, 250, 500, 1000), `weeks` (2, 4, 12, 26, 52, 104) or `impact`, with its
  `metric`: `co2_kg` (10, 50, 100, 500, 1000), `trees` (1, 10, 50, 100), `water_l` (100, 1000, 10000),
  `waste_kg` (1, 10, 50, 100). The lists only ever get longer.
- `reached_on`: the UTC day the log that reached it was done (accepted, if the app didn't say). Logs are
  counted in the order they were accepted, so one sent late never moves a date. Worked out from the
  logs on each call, nothing is stored; editing or retiring an activity changes nothing.

### `GET /activities/my/export`
- For the gateway's `GET /v1/me/export` (ADR 0007). Every submission of the caller's, oldest
  first, with every stored field (`notes`, `attributes`, `proof_url`, `impact`,
  `idempotency_key`, `created_at`, `done_at`) and the activity's title, plus the `/my/stats` totals:
  ```json
  {"submissions": [{"id": "UUID", "user_id": "UUID", "activity_id": "UUID",
                    "activity_title": "Bike to work", "earned_points": 5, "impact": {"co2_kg": 2.52},
                    "proof_url": null, "notes": "Rainy", "attributes": {"distance_km": 12},
                    "idempotency_key": null, "created_at": "...", "done_at": null}],
   "stats": {"total_points": 5, "total_logs": 1, "impact": {"co2_kg": 2.52}},
   "favourites": [{"activity_id": "UUID", "activity_title": "Bike to work", "position": 0,
                   "created_at": "..."}]}
  ```
  `favourites` lists every favourite, those whose activity is inactive too.

### `GET /activities/my/favourites`, `PUT /activities/my/favourites`
The person's own shortcuts to log (the gateway's `/v1/me/favourites`), in `favourite_activities`.
- `GET` **200** – `{"items": [<activity>, ...]}`: the same fields as a catalogue item, in the
  person's order. Activities that are inactive are left out, not forgotten: they're back once
  reactivated.
- `PUT` `{"activity_ids": ["UUID", ...]}` replaces the list (`[]` clears it) and answers like
  `GET`. At most 12, no duplicates, no other fields (**422** `validation_error`). Every id must
  be an activity listed now, else **422** `unknown_activity` (the same for a missing and an
  inactive one, nothing saved). Favourites the caller can't see (inactive activities) stay
  after the new list while the total stays within 12. A favourite kept across a `PUT` keeps
  its `created_at`.
- Per person, serialised with that person's logs and their account deletion (`lock_user_logs`);
  the activities are locked `FOR SHARE` while checked, so one can't be deleted mid-way.
  Deleting an activity deletes its favourite rows (cascade).

---

## Internal Endpoints

Service-to-service only (never exposed by the gateway); require `X-Internal-Secret` equal to
`INTERNAL_SECRET` (unset: always refused). Not under the `/activities` prefix.

| Method | Path | Purpose |
| --- | --- | --- |
| `DELETE` | `/internal/users/{user_id}` | Delete a deleted account's data |

### `DELETE /internal/users/{user_id}`
- Called by auth-service's account deletion outbox (ADR 0007). Deletes every `user_activities`
  row of theirs, their `favourite_activities` and any award still in `award_outbox`, so nothing of theirs reaches the
  leaderboard afterwards, and writes a tombstone (`deleted_users`, the bare id) in the same
  transaction: a later `POST /activities/log` or `PUT /activities/my/favourites` for the id,
  even with a token auth-service accepted just before the deletion, is the generic **401** and
  writes nothing. **204**, also when there was nothing to delete (idempotent); **401**
  without the right secret.

---

## Rate Limiting
- Submission logging (`POST /activities/log`) applies a sliding-window limiter keyed by `<user_id>:<client_ip>`.
- Configurable via:
  - `RATE_LIMIT_SUBMISSION_PER_MINUTE`
  - `RATE_LIMIT_SUBMISSION_WINDOW_SECONDS`
  - `RATE_LIMIT_REDIS_URL` (counts in Redis while it answers; unset, down or slower than 0.5 s: in each process, bounded).
- Past it: **429** `rate_limited` with `Retry-After`.

---

## Integration Notes
- Activity service depends on Auth service for token verification and uses the same RS256 trust chain.
- Awards reach the leaderboard through a transactional outbox (`app/services/award_outbox.py`):
  published to RabbitMQ as `activity.logged` v1 (`docs/events.md`) when `RABBITMQ_URL` is set, otherwise `POST
  /internal/leaderboard/update` on `LEADERBOARD_SERVICE_URL` with `X-Internal-Secret`. Each award
  carries `event_id` = the submission id, so delivering it twice is harmless. The outbox also keeps
  the submission's request id and sends it as the envelope's `correlation_id` (not in the HTTP body). Worker settings:
  `OUTBOX_POLL_SECONDS`, `OUTBOX_BATCH_SIZE`, `OUTBOX_RETRY_MAX_SECONDS`, `OUTBOX_WORKER_ENABLED`.
- Logging and configuration share the `eco_common` utilities, ensuring consistent structured logs and sensitive-field redaction.

---

## Typical Usage Flow
1. **Admin** creates one or more activities via `/activities/`.
2. **End user** logs in through auth service, then hits `/activities/log` to record completions.
3. Users retrieve personal history (`/activities/my`) or stats (`/activities/my/stats`).
4. A super admin reviews logs via `/activities/submissions`, applying filters/pagination as needed.
5. The leaderboard receives each award from the outbox (RabbitMQ or HTTP).
