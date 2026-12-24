---
name: community-goal-ui
description: Community goal screens (feature/app-community-goal, 2026-12-24): goal card states, bar tokens, contribution line rule, e2e goal lifecycle and its cross-test effects
metadata:
  type: project
---

Built 2026-12-24 on feature/app-community-goal (PR 3 of 3 of the goal work; backend merged before).

- The only progress bar in the app: `ProgressBar` (packages/ui) with `goalFill`/`goalTrack`
  tokens (light #1A7340 on #C6EBD3, 4.54:1; dark #9BE8B6 on #0F2419, track 1.22:1 vs card after
  design asked for a softer well). Guidelines §4 "No targets" was rewritten to allow exactly this one.
- Design round (2026-12-24): lead with what we did ("6.4 t CO₂ saved together", subheading accent),
  then "of our 10 t goal · 12 days to go" small muted; ended "Together we saved 8.2 t CO₂" +
  "82% of our 10 t goal. Thank you…"; on wide the card heads the numbers' column (not full width);
  no separate accent line after logging: the "Your part" line ends ", added to our goal".
- Goal amounts use `goalAmount` (format.ts), scale fixed by the target as formatImpact's rules:
  so 6,400 of 10,000 kg reads "6.4 of 10 t CO₂" (the brief's example said kg; rules won).
- The card is hidden while loading and when the goal is null (no placeholder: there's often no
  goal); a fetch error with no data shows a warning Notice with Try again.
- `goal_contribution` has no state: "added to our goal" also needs the cached goal (same id,
  in progress or reached; reviewer: keep it when this log tipped it), via `useAddsToGoal`.
- Test helper `mockGateway` defaults `GET /v1/community/goal` to `{goal: null}`.
- e2e `goal.spec.ts` skips unless the API is localhost (public data), ends the goal tomorrow
  (midnight-safe), and screenshots states from fixtures via `route.fetch()` + `fulfill({response,
  json})` (keeps the CORS headers). It runs only in the desktop project and drives a phone context itself (two
  projects would race for today's goal: 409 goal_overlap). While it runs, the smoke test's
  phone band check sees the goal card as the first card (bandLeavesRoom accepts it).

**Why:** owner/product brief for the goal; never leave a goal covering today on the shared stack.
**How to apply:** any new goal UI reuses these tokens and words; any new e2e that creates a goal
parks it on a random 1000-1999 day in `finally`. Related: [[canvas-gradient]], [[app-stack-gotchas]]
