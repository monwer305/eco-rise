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
- The whole backend is built behind `CIRCLES_ENABLED` (off): circles, invites, reports, counting, numbers, shared
  challenges, gateway routes and black-box suite (CI runs its own stack with circles on).
- App screens built: My circles, start, join, invite, people (report, block, leave, owner controls), two-person
  numbers, new challenge, blocked people in Settings. Tested in a browser against a real stack with circles on.
- The main Circle screen is a plain page until the owner picks a direction from the mock-ups in
  `/mnt/c/workspace/ecorise-palette-preview/circles-options/` (A "Our meadow", recommended, or B "Our line"). It must
  also show when a running challenge's activity was retired (ADR 0013). Mock-up code: local branch
  `preview/circles-mockups`, sign-in guard off, never merge or push it.
- Pictures of every built screen: `/mnt/c/workspace/ecorise-palette-preview/circles-screens/`.
- `fix/log-button-size` waits for the owner: the approved images show the small button (known issue 55).
- Before the flag is on for real users: the owner's four decisions (minimum age, who gets reports, staging, consent
  text, a draft in the app), whether known issue 54 (overlapping circles) is acceptable, known issue 57, and 52 before Sentry is on.

## What shipping the circles PRs taught
- A new field in a gateway answer needs its gateway schema, `make openapi` and the API client in the same PR: the
  contract check fails otherwise (PR #90).
- A stacked branch with several merge bases can show a conflict, or start no CI, on GitHub although it merges cleanly
  locally: merge `origin/develop` into it and push.
- Black-box with circles off: run without `--require-tags circles`; that flag makes a skipped suite fail on purpose.
- Test screens against a real stack before the last PR: `/tmp`-style fakes proved the screens, the live run proved the
  contract. An independent read of consent and safety wording found false reassurances after timeouts: ask for it again.
