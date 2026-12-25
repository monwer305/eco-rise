---
name: project-phase4-plan
description: Phase 4 (Belonging) order, design decisions and the owner decisions still open, as of 2026-12-24
metadata:
  type: project
---

Owner asked on 2026-12-24 to move on to Phase 4 after the release setup, with product and architect briefs before code.
Order: circles with one shared challenge, milestones and streaks, weekly story, push, local view. Design: ADR 0013.
**Why:** everything group-shaped needs circles; push needs store accounts; local view needs enough people nearby.
**How to apply:** follow ADR 0013's PR plan (rename to community-service, `done_at` on events, internal names endpoint first).
Circles stay behind `CIRCLES_ENABLED` until the owner decides minimum age (16+ recommended), who receives reports, staging,
and the final consent text. A security review of the ADR before coding found 4 majors: repeat that for features showing group totals.

## Circles progress (2026-12-25)
- Backend for tables, create, invites, join, members, removals, blocks and reports is built, one small stacked
  PR each ("Circles 1" to "Circles 10"), all behind `CIRCLES_ENABLED` (off; not in Compose or Kubernetes yet).
- Next, in order: counting and when numbers show (sets `counting_since`, with a backfill), shared challenges,
  gateway routes with black-box suites, then a product and designer brief and the app screens.
- Before the flag is on for real users: the owner's four decisions (minimum age, who gets reports, staging,
  consent text), known issue 53 (former members can't report), and 52 before Sentry is on.
