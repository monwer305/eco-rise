# 🏆 Community Service

Formerly leaderboard-service (ADR 0013). Aggregates EcoRise user points and exposes leaderboard APIs for client applications. Receives score updates from the Activity Service while relying on the Auth Service for JWT validation.

## Features
- Cumulative + monthly point tracking per user.
- Global and monthly leaderboard endpoints with optional Redis caching.
- Per-user rank lookup.
- Internal HTTP endpoint to increment scores when operating in synchronous mode.
- Optional RabbitMQ consumer for `activity.logged` v1 events and the legacy flat `activity.completed` body (ADR 0010).
- Admin-triggered full rebuilds and snapshot persistence.
- Async SQLAlchemy with PostgreSQL, optional Redis caching, and shared `eco_common` utilities.

## Getting Started

### 1. Install dependencies
```bash
cd services/community-service
poetry install
```

### 2. Configuration
Update `config.yml` (or set `CONFIG_FILE` env var). Key settings:
```yaml
DATABASE_URL: "postgresql+psycopg://eco:eco123@localhost:5432/leaderboard"
REDIS_URL: null                        # optional cache; null: in this process. While it is down or slow: no cache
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
make deps-up && make migrate SERVICE=community-service   # from the repo root
```

### 4. Run the service
```bash
CONFIG_FILE=config.yml poetry run uvicorn app.main:app --host 0.0.0.0 --port 8005 --reload
```

## API Overview
| Method | Path | Description | Auth |
| --- | --- | --- | --- |
| GET | `/health` | Liveness probe; `consumer` shows the RabbitMQ consumer's state (`consuming`, `reconnecting`, ...) | Public |
| GET | `/leaderboard/global` | Global leaderboard (total points). Each entry: `rank`, `user_id`, `anonymous`, `display_name`, `avatar_url`, `total_points`, `monthly_points`; only people who chose to be public have a `user_id`, name and picture (ADR 0006, 0009; `avatar_url` is `null` for anonymous people and for public people without a picture) | Public |
| GET | `/leaderboard/monthly` | Monthly leaderboard | Public |
| GET | `/leaderboard/me` | Current user rank + stats | Bearer |
| GET | `/leaderboard/me/export` | Everything kept about the caller (data export): `score` (or null), `score_events`, `counted_in` (days and activities they were counted in), `cheers`, `leaderboard_snapshots` (their entries in stored snapshots), `circles` (name, role, join date, consent and their own `show_pair_totals` in the circles they're in; nothing about other members), `circle_removals` (circles they were removed from: the circle's name then, date), `circle_blocks` (when they blocked someone, never who), `circle_reports` (open reports they made: circle name, reason, date, never about whom) | Bearer |
| GET | `/community/impact` | Everyone together: `people`, `logs`, `impact`, `amounts_shown` (`period` = today, week, month, all). Amounts need `COMMUNITY_MIN_PEOPLE` (default 3) different people behind them (ADR 0016): below that `amounts_shown` is false, `logs` is the number of people and `impact` is `{}`; a single metric too few contributed to is left out. `people` and `cheers` always show | Public |
| GET | `/community/goal` | `{"goal": {id, title, metric, target, starts_on, ends_on, progress, state, progress_shown}}`: the goal covering today, else the latest one that ended in the last 3 days, else `{"goal": null}`. `progress` = everyone's impact in `metric` over the period (summed from `activity_daily_totals` on read, never stored; may exceed `target`); with fewer than `COMMUNITY_MIN_PEOPLE` contributors `progress_shown` is false and `progress` 0, or the target once reached; `state` is right either way: `reached` once the real progress >= target (also after the end), else `ended` after `ends_on`, else `in_progress`. Goals never overlap (an exclusion constraint) | Public |
| GET | `/community/recent` | Recent activity, as groups only: a page (`limit` 1-20, default 10; `offset` always 0, `total` = items returned) of `{activity_id, people, window}`, `people` = different people who logged that activity in the window: `last_hour` = 10 to 70 minutes ago, `earlier` = 70 minutes to 24 hours ago (by `score_events.occurred_at`; the last 10 minutes are never shown). Only groups of at least `COMMUNITY_MIN_PEOPLE` (default 3) people. Ordered `last_hour` then `earlier`, by `activity_id` within each (never by count). No ids, names, times, impact or points. One person counts once per group, however often they logged; a deleted person's events keep counting once under their stand-in id (ADR 0007). The same for everyone, kept in-process 60 s; a failed query is not kept. Reads existing rows only: no new table or personal data, so export and deletion are unchanged. Privacy (differencing): comparing two polls can show that someone logged an activity about 10 or 70 minutes earlier (a count changing as an event enters or leaves a window), never who; limited by the 10-minute delay, the 60 s cache and the minimum crowd of 3. For a small community, raise `COMMUNITY_MIN_PEOPLE` | Public |
| GET | `/community/activities` | Page of the same, per activity, most people first. An activity can also be hidden because its amounts would give away those of a hidden one (`app/services/small_groups.py`), the same for everyone and on every route; with a token, each item's `others` leaves the caller out and `cheered` = whether they cheered it today (`others_logs` / `others_impact` stay null in the list) | Public (token optional) |
| GET | `/community/activities/{id}` | One activity; with a token, `others` = people other than the caller, `others_logs` / `others_impact` = their logs and impact (null when `amounts_shown` is false; the caller's own events subtracted, so the same whether or not those have arrived yet) and `cheered` = whether they cheered it today | Public (token optional) |
| POST | `/community/activities/{id}/cheers` | Cheer everyone who did it today (once per person per day; again is a no-op); returns today's counters. `404 nothing_to_cheer` if nobody did it today | User |
| DELETE | `/community/activities/{id}/cheers` | Take back today's cheer | User |
| GET | `/community/me/cheers` | Cheers the caller's logs received (`days` 1-365, default 30; `limit`, `offset`): a page of `{day, activity_id, cheers}`, per UTC day and activity they logged, `cheers` = different *other* people who cheered that activity that day (their own cheer doesn't count; a cheer counts whenever in the day they logged), only items with cheers, newest day first; plus `days`, `since`, and over the whole window `cheers` (sum) and `people` (different cheerers). Counts only, never who. Derived from `activity_daily_people` and `activity_daily_cheers`, nothing stored | User |
| GET | `/community/me/milestones` | What everyone reached together (ADR 0014). `reached`: `{metric, threshold, reached_on, you_were_part}`, newest first: `reached_on` is the first UTC day everyone's total was at or above it (co2_kg 100 to 1,000,000; trees 100 to 100,000; water_l 10,000 to 1,000,000; waste_kg 100 to 10,000, in powers of ten; the lists only get longer), `you_were_part` whether the caller's first log with that metric was accepted by the end of that day. `next`: `{metric, threshold, total}`, the first one not reached yet, for metrics that have started. No names, no numbers of people, nothing about how much was the caller's. Crossings and totals are kept in Redis for 60 s when there is one, `you_were_part` never | User |
| GET | `/community/me/story` | The last full week, Monday to Sunday in UTC by when logs were accepted; it switches on Monday at 01:00 UTC (ADR 0015). `week`: `{starts_on, ends_on}`. `together`: `{people, logs, impact, activities: [{activity_id, people}]}`, the same for everyone, kept 5 minutes; null with fewer than 10 people, and an impact metric or activity of fewer than 10 is left out; the 3 activities with the most people. `shared_milestones`: `{metric, threshold, you_were_part}`, reached that week. `your_part`: `{logs, activities, impact, cheers_received}`, `activities` = how many different ones, `cheers_received` null when none; null without logs that week, never cached. `503 service_unavailable` if counting takes over 10 s | User |
| POST | `/circles` | Start a circle: `name` (1-40 chars, trimmed, something visible, no control or format characters except emoji joiners), `time_zone` (IANA, never changes), `consent_version` (integer, currently 1). 201 with the circle; Optional `Idempotency-Key` header (1-255 printable characters, no spaces; 400 `invalid_idempotency_key`): repeated with the same name and time zone, it answers 200 with the circle it started and `Idempotent-Replayed: true`, also at the limits; with others, or once the circle was renamed, 409 `idempotency_key_reused`. The key is forgotten when the person leaves or the circle closes. 409 `consent_outdated`, `display_name_required`, `too_many_owned_circles` (3), `too_many_circles` (10, owned ones included); 422; 503 `names_unavailable` | User |
| GET | `/circles` | Page of the caller's circles, in the order they joined: `id`, `name`, `time_zone`, `created_at`, `member_count`, `my_role` (`owner`, `member`), `my_member_id` (never a user id), `show_pair_totals` (the caller's own), `invite_expires_at` (null unless the caller is the owner and the invite still works); next to the page fields, also when it is empty, `consent_version`: the one to agree to when starting a circle | User |
| GET | `/circles/reportable` | Page of the circles the caller can still report from outside: its owner removed them in the last 30 days, lifted or not (never says which), and they aren't in it now. `circle_id`, `name` (the circle's name then), `report_until`; the latest removal first; `Cache-Control: no-store`. Not circles they left: no record is kept of that | User |
| GET | `/circles/{id}` | One of them, plus `numbers`: `{state, first_shown_on, updated_on, this_week, last_week}`, each week `{starts_on, ends_on, counted_from, logs}`. `state`: `too_few_members` (alone), `pair_not_agreed`, `starting` (they show on `first_shown_on`), `shown`; both weeks are null unless `shown`. `logs` is everyone's together, up to yesterday (`updated_on` is the circle's today; a day settles for 5 minutes, so they move at 00:05), only from days after the caller joined: `counted_from` is that first day when it falls in the week, and `last_week` is null if they joined on its last day or later; also `challenge` (the one that isn't over, else the last one) and `previous_challenge` (the one before), never a cancelled one, each null or `{id, activity_id, activity_title, activity_noun, target, starts_on, ends_on, state, counted_from, logs, impact, reached}`: `state` = `upcoming`, `running`, `closing` (over, late logs still count: until 48 hours after its end and the midnight that follows) or `finished`; the numbers come from the same days as the weeks and are null unless `numbers.state` is `shown`, and for someone who joined on its last day or later; with `counted_from`, `reached` is null until `finished`, then it is about everyone's logs, while `logs` and `impact` stay the caller's part; 404 for a circle the caller isn't in, exactly as for one that doesn't exist | User |
| PATCH | `/circles/{id}` | Owner only (another member 403 `owner_only`, others 404): `{name}`, same rules as creating. 200 with the circle | User |
| DELETE | `/circles/{id}` | Owner only: closes it for everyone. 204 | User |
| GET | `/circles/{id}/members` | Members only: page of `id` (the member reference), `name` (null if they have none now, auth-service doesn't answer, or there is a block between them and the caller), `role`, `is_me`; longest-standing first | User |
| POST | `/circles/{id}/leave` | 204. An owner with others sends `{successor_id}`, a member reference in this circle, who becomes owner (the invite ends): 409 `successor_required` without it, `404 successor_not_found` if they aren't in it. An owner who is alone closes the circle. Optional `report: {reason, member_id?}`, with the rules, limits and errors of `POST .../reports`: if it's refused, they haven't left | User |
| DELETE | `/circles/{id}/members/{member_id}` | Owner only: removes the member, who can't join again (their codes answer `404 invite_not_found`) until it is lifted. 204; 409 `not_yourself`; `404 member_not_found`, also for a member of another circle | User |
| GET | `/circles/{id}/removals` | Owner only: page of `id`, `name_then` (as the owner saw it then; null if it couldn't be looked up, and after a change of owner), `removed_at`, newest first | User |
| DELETE | `/circles/{id}/removals/{removal_id}` | Owner only: lets them join again. 204; `404 removal_not_found`, also when it was lifted before. It leaves the list but is kept, so they can still report the circle | User |
| POST | `/circles/{id}/members/{member_id}/block` | Any member: from then on neither sees the other's name in any circle, and neither can join a circle the other owns. Nobody leaves, nobody is told. 204, also when repeated; 409 `not_yourself`; `404 member_not_found` | User |
| PUT | `/circles/{id}/pair-totals` | Members of a circle of two: `{show, other_member_id}`: `show` (a strict boolean), whether the caller agrees that its numbers show; they count once both agreed. `other_member_id`: the member reference of the person they agree with, needed with `show: true` (422 without it, or null); not the only other member (any more): 409 `pair_changed`, nothing changes. Ignored when withdrawing, which needs only `show: false`. 200 with the circle, whose `show_pair_totals` is only ever the caller's own choice; withdrawing with one member or more than two is 409 `not_a_pair` | User |
| POST | `/circles/{id}/challenges` | Owner only (another member 403 `owner_only`, others 404): `{activity_id, target, days}`, both strict integers: `target` 1-100,000 logs of everyone together, `days` 3-31. 201 with `{id, activity_id, activity_title, activity_noun, target, starts_on, ends_on}`: `activity_title` and `activity_noun` (`{one, many}`, what its logs are called when counted, or null) are copied from the activity then; whole days of the circle's time zone, from its next midnight. 409 `challenge_running` while one isn't over (upcoming ones too); 422 `activity_unavailable` for an unknown or retired activity; 503 `activities_unavailable` without an answer from activity-service; 10 a minute per person, counted apart (429 with `Retry-After`) | User |
| DELETE | `/circles/{id}/challenges/{challenge_id}` | Owner only: calls it off and deletes it, with what was counted. 204; `404 challenge_not_found`, also when it is over or cancelled already, or another circle's | User |
| POST | `/circles/{id}/reports` | Members, and for 30 days someone the owner removed, lifted or not (the circle only: with `member_id` always `404 member_not_found`): report the circle, or one member with `member_id`, to the operators: `reason` = `harassment`, `hate`, `sexual_content`, `spam`, `other`. 204, also when the caller has an open one about the same target (nothing changes); nobody in the circle is told. 409 `not_yourself`, `too_many_open_reports` (20 per person); `404 member_not_found`; 10 a minute per person, counted apart from invite codes | User |
| GET | `/blocks` | Page of people the caller blocked: `id`, `name_then`, `created_at`, newest first | User |
| DELETE | `/blocks/{id}` | Takes a block back. 204, `404 block_not_found` | User |
| PUT | `/circles/{id}/invite` | Owner only (another member 403 `owner_only`, others 404): a new invite `{code, expires_at}`, replacing the one before. 16 Crockford base32 characters, valid 7 days, shown this once: only the SHA-256 is stored | User |
| DELETE | `/circles/{id}/invite` | Owner only: ends the invite. 204, idempotent | User |
| POST | `/circles/invites/preview` | `{code}` (at most 64 characters: any case, spaces, hyphens; O = 0, I and L = 1): `name`, `member_count`, `owner_name` (null if the owner has none now), `consent_version` to agree to, `already_member`. `404 invite_not_found` for any code that doesn't work, whatever the reason; 503 `names_unavailable` | User |
| POST | `/circles/join` | `{code, consent_version}`: 201 with the circle, or 200 if already a member (nothing changes). `404 invite_not_found`; 409 `consent_outdated`, `display_name_required`, `too_many_circles` (10), `circle_full` (50); 503 `names_unavailable` | User |
| POST | `/internal/leaderboard/update` | Apply a score event (HTTP mode): 201 applied, 200 duplicate | Internal secret |
| DELETE | `/internal/users/{id}` | A deleted account (auth-service's outbox, ADR 0007): deletes their score and cheers; replaces their id in `score_events`, `activity_daily_people` and snapshot entries with one random stand-in (people counts stay true, event ids still dedupe); totals untouched; takes them out of their circles (the longest-standing member of one they owned becomes its owner and its invite ends, an empty one closes) and deletes removals of them and blocks by or of them, and clears their id on reports (the report stays); writes a tombstone (`deleted_users`) so later score events for the id are ignored (200, `applied: false`) and its cheers are refused (401); clears the board cache. 204, idempotent | Internal secret |
| GET | `/admin/circles/reports` | Page of reports, open ones first (oldest first): `id`, `circle_id`, `circle_name`, `target_ref`, `reason`, `reporter_user_id`, `reported_user_id`, `created_at`, `handled_at`. The only circles answer with user ids. Sent with `Cache-Control: no-store`. Works with `CIRCLES_ENABLED` off too, like the next two | `super_admin` |
| POST | `/admin/circles/reports/{id}/handled` | Dealt with: clears both person ids, keeps the rest. 204, idempotent; `404 report_not_found` | `super_admin` |
| DELETE | `/admin/circles/{id}` | Close any circle; reports about it stay. 204, 404 | `super_admin` |
| POST | `/admin/leaderboard/recalculate` | Rebuild leaderboard caches | `super_admin` |
| POST | `/admin/community/goals` | Set a community goal: `title` (1-80 chars, trimmed), `metric` (an impact metric), `target` (> 0, in the metric's unit), `starts_on`, `ends_on` (UTC days as plain `YYYY-MM-DD`, both included, at most 366 days; datetimes and timestamps are 422). 201 with the goal as in `GET /community/goal`; `422 validation_error` (unknown fields too); `409 goal_overlap` if another goal shares a day | `super_admin` |
| PATCH | `/admin/community/goals/{id}` | Change some fields (none may be null); the result is checked like a new goal; once a goal has ended only `title` may change (else `409 goal_ended`). 200 with the goal, 404, 409 `goal_overlap`, 422 (titles with control or format characters too: bidi overrides, zero-width space/joiners, BOM; so emoji joined with ZWJ are refused, accepted since admins write titles) | `super_admin` |

Circles (ADR 0013) are off by default: with `CIRCLES_ENABLED: false` every `/circles` and
`/blocks` route answers like an unknown one and is absent from `/openapi.json`. The `/admin/circles`
routes, the `ecorise_circle_reports_open` metric, the export and account deletion work either way.
Preview and join together allow 10 tries a minute per person (429 with `Retry-After`), counted in
Redis when `REDIS_URL` is set and it answers, else in this process.

Public (token optional) routes: a token that is sent but invalid (expired, wrong type) is a **401**
`unauthorized`, never an anonymous answer, so the app knows to refresh it; send none to read
anonymously.

### RabbitMQ Mode
- When `RABBITMQ_URL` is set the service connects to the declared exchange/queue and consumes events. The queue is bound to `RABBITMQ_ROUTING_KEY` (`activity.completed`, the legacy flat body) and to `activity.logged` (the v1 envelope, `docs/events.md`); both forms count once per `event_id`. An unknown event type or `schema_version` is dead-lettered.
- Successful messages update user scores and invalidate the cache. Duplicates (same `event_id`) are acknowledged and ignored.
- A message that fails is retried once, then dead-lettered to `leaderboard_queue.dead` via the `<exchange>.dlx` exchange. Malformed messages go straight there.
- The HTTP endpoint remains available for testing/fallback when running in hybrid environments.

### Score events
Both paths take the same event:

```json
{"event_id": "<submission uuid>", "user_id": "<user uuid>", "points": 60,
 "activity_id": "<activity uuid>", "impact": {"co2_kg": 2.52},
 "occurred_at": "2026-12-22T12:00:00Z", "source": "activity"}
```

`points` may be 0 (an activity worth no points still counts). With `activity_id`, a new event
also updates the shared counters (`activity_daily_totals`, `activity_daily_people`) in the same
transaction, so a replay never counts twice; `impact` keeps known metrics (others are ignored)
and rejects negative values. See [ADR 0005](../../docs/adr/0005-shared-impact-counters.md).

`event_id` is required and makes the update idempotent. `occurred_at` (default: now) decides the
month the points count toward; a late event from a past month only adds to the total.
`monthly_points` restarts every month.

## Tech Stack
- FastAPI, SQLAlchemy 2.0 (async), PostgreSQL with Flyway migrations
- Redis (optional), python-jose for JWT verification
- Shared `eco_common` modules for logging/config/rate limiting
- Tested with `pytest` / `pytest-asyncio`

## Future Enhancements
- Organisation-scoped leaderboards
- Seasonal resets and analytics snapshots
- WebSocket feeds and badge triggers
