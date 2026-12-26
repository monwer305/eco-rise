# 0016. Amounts need at least three people

- **Status:** Accepted
- **Date:** 2026-12-26

## Context
The shared counters ([ADR 0005](0005-shared-impact-counters.md)) were exact from the first log, without a
login. When one person was behind a number, it was that person's number. Leaving out small groups altogether
would also take away "you and 1 other", which is what a small community has to offer.

## Decision
**People are always shown,** from 1 up, without a login too: `people`, `others` and cheers.

**Amounts need three different people,** the caller included: logs, each impact metric and the progress of
the community goal. Three, because of two people each can subtract their own part and has the other's.
`COMMUNITY_MIN_PEOPLE` (default 3) sets it, for the groups of `/community/recent` too. It can't be lower than
3, so no configuration switches the protection off. The weekly story keeps its own 10 ([ADR 0015](0015-weekly-story.md)).

**Totals** (`/community/impact`): logs by the people of the period, each metric by the people who
contributed to it. A metric below the floor is left out.

**Per activity** (`/community/activities[/{id}]`, the answers to a cheer, a new log's `together`): hidden when fewer than
three people did it in the period; a metric fewer than three contributed to is left out of an activity that is shown.

**What is hidden can't be read as the total minus what is shown.** For logs and for each metric: when the
hidden part comes from fewer than three people together, the smallest visible activity that has it (fewest
people, then lowest id) is hidden as a whole as well. This is worked out over the whole period, never a page,
so it is the same on every page and route and for every caller. Lists are ordered by people, then by the logs
as shown, so the order tells nothing either.

**The goal:** below the floor `progress` isn't shown, but `state` stays true: reached is shown as reached.

**In the API** nothing becomes nullable, as `/v1` clients rely on that. `amounts_shown` and `progress_shown` say whether
the numbers are real, and clients must check them. When false, `impact` is empty, `logs` is the number of people
(true as "at least": everyone logged once or more), `others_logs` and `others_impact` are null, and `progress` is 0, or
the target once reached. The gateway adds a caller's new log only to amounts that are already shown.

**Who contributed to a metric is approximate:** whoever did an activity on a day it had some of that metric. The
daily counters don't keep whose it was. If one of three people entered a distance and two entered none, that day's
CO₂ counts as from three. Exact would be reading `score_events`, much heavier on routes open to everyone.

## What it does not stop
- **Watching over time.** Comparing the numbers before and after a log gives that log.
- **Comparing periods.** This month minus this week, or two overlapping ones, can leave fewer than three people.
- **Combining logs and metrics.** Many activities have a fixed impact per log, and the catalogue is public. With two
  hidden activities, the hidden rest of the logs and of the CO₂ can be two equations with two unknowns, which gives both. The check
  is per amount, not over all of them together.
- **People comparing notes.** Two of three can work out the third's part.
- **One person with several accounts.** Accounts are free: logging with two of them next to one other person reaches three,
  and subtracting their own logs leaves the other's.
- **The leaderboards.** `/leaderboard/global` and `/monthly` are open without a login and give the points of every entry, anonymous
  ones too. With the points per log in the public catalogue, that hints at how much someone did.
- **Shared milestones** ([ADR 0014](0014-milestones-derived-on-read.md)) have no floor: `next[].total` is everyone's exact
  total per metric, for anyone signed in ([known issue 70](../known-issues.md)).
- **The number of people itself:** "1 person" still says that someone did it.
- **An admin** can find a hidden progress by changing the target until the state flips.

So this keeps the app from pointing at one person's numbers. It doesn't make the counters anonymous.

## Consequences
- In a beta of 20 to 50 people, the number of people is always there, but today's totals and those of rarely done activities
  are missing until three joined. One rare activity can also hide a second, more popular one for the day.
- Every per-activity answer counts all activities of the period, in one statement. With a million rows in
  `activity_daily_people`, all time took 1.5 s (today 20 ms), and the all-time total 0.3 s. When that gets slow, keep the
  answer for a few seconds or store people per activity and period; no index helps a count over everything.

## Alternatives considered
- **A floor on everything, people too:** hides that you're not alone, exactly when it matters most.
- **Rounding or noise:** the numbers would no longer add up to what people logged, and small ones stay recognisable.
- **Nullable numbers:** clearer than a stand-in with a flag, but breaking for `/v1`.
- **An "other activities" row instead of hiding a second one:** still the total minus the visible ones.
