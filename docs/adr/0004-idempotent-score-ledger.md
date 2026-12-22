# 0004. Leaderboard scores are an idempotent event ledger

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
Points reach leaderboard-service as RabbitMQ messages or, without RabbitMQ, as HTTP calls to
`/internal/leaderboard/update`. RabbitMQ delivers at least once and HTTP calls get retried, but
each delivery added the points again. Totals were read, changed in Python and written back, so
concurrent awards overwrote each other. Monthly points were never reset.

## Decision
- Every score event carries an `event_id`: the activity submission's id. It is required on
  `/internal/leaderboard/update` and in `activity.completed` messages.
- leaderboard-service records each event once in `score_events` (`event_id` primary key,
  `INSERT ... ON CONFLICT DO NOTHING`). A duplicate returns 200 with `applied: false` and
  changes nothing; a new event returns 201.
- The same transaction updates `user_scores` with one `INSERT ... ON CONFLICT DO UPDATE`, so
  concurrent awards can't lose updates. `monthly_period` holds the month that
  `monthly_points` belongs to; the update restarts it when the month changes, and the monthly
  board only shows rows for the current month.
- An event's month is when it happened (`occurred_at`, clamped to at most 5 minutes in the
  future), so a late event from last month adds to the total but not to this month.
- The consumer retries a failed message once, then dead-letters it to `leaderboard_queue.dead`.
  Legacy messages without `event_id` get a deterministic UUIDv5 from their content.

## Consequences
- Any producer can safely re-send events, which makes an outbox or a re-send job on the
  activity side straightforward (see known issue 1).
- `score_events` grows with every award; it is the audit trail and can rebuild `user_scores`.
- A new producer of points must supply a stable, unique `event_id`.
