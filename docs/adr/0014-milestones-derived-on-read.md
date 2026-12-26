# 0014. Milestones are derived on read, and there is no streak

- **Status:** Accepted
- **Date:** 2026-12-25

## Context
Phase 4 wants to tell people that what they did adds up: their 100th log, their 12th week, the day
everyone together passed a tonne of CO₂. The roadmap called it "milestones and forgiving streaks".
A streak, however forgiving, is a number that can end, and `docs/product.md` says never to shame.

Everything needed is already stored: a person's logs with their impact as it was when logged
(`user_activities`, activity-service), and everyone's impact per activity and UTC day
(`activity_daily_totals`, community-service, [ADR 0005](0005-shared-impact-counters.md)).

## Decision
**No streak.** What we count is *weeks you took part*: a total that only grows. No field, name or
text says or means a run of weeks, a break, a best or something about to expire. After a quiet
month the personal answer is the same as before it. We don't show a "next" personal milestone:
that would be a target nobody asked for. The shared part has one, as everyone fills it together.

**Derived on read, nothing stored.** No table, no column, no event. The rows above are the truth;
a milestone is a question about them.

**Personal part** (activity-service, `GET /activities/my/milestones`), from the caller's logs:
- Counted: logs, distinct weeks, and impact per metric. A log counts as it was saved: editing or
  retiring its activity changes nothing.
- A week starts on Monday, in **UTC**, and is that of `done_at`, or `created_at` when the app didn't
  say when it was done. A log near the boundary can land in the neighbouring week, so apps must not
  promise "this week is counted".
- **Acceptance order.** The log that reaches a threshold is found in the order the logs were accepted
  (`created_at`, then `id`), and `reached_on` is the UTC day that log was *done*. So a log sent late
  adds to the totals but never changes a date already shown. The price: it can reach a milestone
  whose date is earlier than that of the one before it.
- This **amends [ADR 0011](0011-service-boundaries-and-split-triggers.md)**, which put milestones in
  community-service: a person's logs, with `done_at`, are owned by activity-service, which has them
  at once, without waiting for the event.

**Shared part** (community-service, `GET /community/me/milestones`, module `app/milestones/`):
- `reached_on` is the first UTC day on which everyone's running total was at or above the threshold.
- `you_were_part`: the caller's first log with that metric was accepted on or before that day. It is
  by day and by acceptance (`score_events.occurred_at`, as the daily totals are), not by who came
  first within the day. It says nothing about how much, or how many others.
- An event delayed in the outbox is added to the day it was accepted, so it can move a crossing to an earlier
  day. `you_were_part` can then, in rare cases, turn from true to false. Accepted: the milestone
  itself stays.
- Crossings and totals, the same for everyone, are kept in Redis for 60 s. `you_were_part` is never
  cached, and there is no copy per process: replicas would disagree. Without Redis it is computed
  for each request.

**The gateway** composes both in `GET /v1/me/milestones`; either part can be missing (`unavailable`).

**Thresholds are add-only,** in code, and pinned by a test in each service. As nothing is stored,
removing or raising one would take something away from people who reached it.

**Privacy:** only the caller's own milestones, from their token; no parameter takes a person. They
don't appear in circles, leaderboards or profiles. A shared `reached_on` tells on which past day a
total was crossed, slightly more than `/community/impact` does, and names nobody. No new personal data, so export and account
deletion ([ADR 0007](0007-account-deletion.md)) stay as they are: with the logs gone, the answer is empty.

## Alternatives considered
- **Store an award when a threshold is passed:** a table of personal data to export and delete, a
  backfill for every new threshold, and a second truth that can disagree with the logs.
- **Weeks in each person's own time zone:** changing the setting would move, add or remove weeks
  already counted. Possible later if the zone is saved with each log.
- **How many people were part of a shared milestone:** in a small community the count points at
  people, and it would need a heavier query. Not in the first version.
- **A current run of weeks,** with pauses or repairs: it still ends, and then says so.

## Consequences
- A new threshold applies to the past at once, with the right date.
- The personal answer reads all of a person's logs each time: fine for thousands (index on
  `user_id`); if it ever isn't, a cache is enough, as everything can be computed again.
- Nothing announces a milestone at the moment it happens. Notifications will have to ask.
- Deleting or correcting logs, if we ever allow it, could take a milestone away: decide then.
