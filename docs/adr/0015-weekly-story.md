# 0015. The weekly story is derived on read, and small numbers are left out

- **Status:** Accepted
- **Date:** 2026-12-25

## Context
Phase 4 wants a weekly story: "Last week you and 213 others…". It should show people that they are part
of something, and must never compare them with others or with an earlier week of their own.

Every log is already in community-service's `score_events`, with the person, activity, impact and
the time activity-service accepted it (`occurred_at`).

## Decision
**One story, of the last full week.** `GET /v1/me/story` (gateway) and `GET /community/me/story`
(community-service, module `app/story/`), without parameters. It has the week, what everyone did
`together`, the `shared_milestones` reached in it ([ADR 0014](0014-milestones-derived-on-read.md)) and
the caller's own part: logs, different activities, impact and cheers received.

**Derived on read.** No table, no event, no "seen" state. The setting `weekly_story` is about being
sent one; opening it in the app is always possible.

**The week** runs Monday to Sunday in UTC, by **when a log was accepted** (`occurred_at`), for both parts
with the same bounds. Milestones count a person's weeks by when an activity was *done*. The two can
differ for a log sent late: `done_at` would make a story already told change for weeks, as a log may say
it was done up to 35 days ago, and the shared counters go by arrival too. So apps say "logged last week",
not "did".

**It switches on Monday at 01:00 UTC,** not at midnight: events reach community-service through an
outbox, and an hour lets ordinary delays settle. After a longer outage a week can still grow.

**A floor of 10 people.** Of a handful of people, a total says too much about each. With fewer than 10
different people in the week (the caller counts), `together` is null. An impact metric or an activity
fewer than 10 people contributed to is left out, and nothing says so. The up to three activities, those
with the most people, carry only the number of people: their logs or impact, taken from the total, would
give away what was left out. The floor is applied before anything is cached.

**The floor is not a guarantee.** `/v1/community/impact` and `/v1/community/activities` publish exact,
live numbers to anyone, without a floor. The same facts can be worked out from them, though rebuilding a
week takes polling them during it. `shared_milestones` has no floor either, as in `/v1/me/milestones`, so
it can show that a metric was logged by only a few. And of ten people, nine who compare notes can work out
the tenth's part. The floor keeps the story from pointing at people; it doesn't make the numbers anonymous.
For the public counters, that is [known issue 60](../known-issues.md).

**Caching.** `together` is the same for everyone and is kept for 5 minutes. Requests that arrive
while a process counts it wait for that count instead of starting their own. The caller's part is never cached.

**Never in it,** in a field, a name or a text: another week, a change or trend, a rank, a percentage, share
or average, a time of day, anyone's id or name, or that somebody was away. Without logs that week the
caller's part is null and the rest is the same as for everyone. No cheers is null, not 0.

**Privacy:** the caller comes from the token, and no parameter takes a person. No new personal data, so
export and account deletion ([ADR 0007](0007-account-deletion.md)) stay as they are: a deleted person's
logs still count, under a random stand-in.

## Left out
- **Older weeks:** they invite comparing.
- **Circles and the community goal:** they have their own pages and their own rules on small groups.
- **Personal milestones:** the app has them from `/v1/me/milestones`, by another kind of week.
- **Push:** comes with notifications, which will have to respect `weekly_story`.

## Alternatives considered
- **Compute and store each week's story on Monday:** a table of personal data to export and delete, and a
  job, for something one indexed read of a week answers.
- **The daily counters instead of `score_events`:** they know who logged what on a day, but not who
  contributed to which metric, so the floor per metric couldn't be checked.
- **Each person's own time zone:** then everyone's `together` would be of a different week.

## Consequences
- The shared part reads all of a week's events when the cache is empty. When that gets slow, store the
  shared part per week (it isn't personal).
- Changing the floor or the shape needs a new version in the cache key.
