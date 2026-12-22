# 0005. Every logged activity is an event; shared counters are built from it

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
EcoRise's purpose is to show people they're not alone ([product](../product.md)): "you and 213
others biked today; together that's 512 kg of CO₂". That needs, per activity and day, how many
people did it and what it added up to in real units. Until now only awards with points reached
leaderboard-service, and an award carried no activity or impact, so neither was possible.

## Decision
- **Impact is defined per activity** in activity-service (`activities.impact`: a number per log,
  or an amount per unit of a submitted attribute), for the metrics in
  `eco_common.enums.ImpactMetric` (`co2_kg`, `water_l`, `waste_kg`, `trees`). A submission's
  impact is computed when it's logged and stored with it, like its points.
- **Every submission is sent** through the award outbox, 0 points included. The event
  (`activity.completed` and `POST /internal/leaderboard/update`) gains `activity_id` and
  `impact`; `points` may be 0. Both fields are optional for the receiver, so older events and
  producers still work (they score, but aren't counted).
- **leaderboard-service keeps the counters**, as the roadmap's community service: it already
  receives every event exactly once (ADR 0004). In the same transaction as a *new* event it
  upserts `activity_daily_totals` (logs and impact per activity per UTC day) and inserts into
  `activity_daily_people` (who, once per activity per day), so a replayed event never counts
  twice. `score_events` also stores `activity_id` and `impact`, so the counters can be rebuilt.
- People are only ever exposed as counts. `/community/...` endpoints are public; with a token,
  `others` excludes the caller.
- The gateway adds `together` (today's counters for that activity) to the log response, best
  effort with a 1 s timeout: logging never fails or waits because of the counters.

## Consequences
- The award event is now "an activity happened", not only "points were earned". Anything new
  about a log that the community side needs (place, group, privacy) travels the same way.
- Days are UTC days. "Today" is slightly off for people far from UTC; per-user time zones are a
  later refinement.
- "People" over a week, month or all time is a `COUNT(DISTINCT user_id)` over the daily rows.
  Fine at this scale; if it gets slow, keep running per-period counters or a HyperLogLog.
- Adding an impact metric is a cross-service change: the enum, a leaderboard migration (one
  column per metric), and the apps' labels.
