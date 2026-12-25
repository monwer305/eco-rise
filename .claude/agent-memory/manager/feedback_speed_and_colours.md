---
name: feedback-speed-and-colours
description: Owner 2026-12-24 - team moves too slowly; still dislikes web app colours after the mint-to-sky gradient (PR #41)
metadata:
  type: feedback
---

Owner said on 2026-12-24 "we are moving too slow... optimize if possible, but don't break the flow".
**Why:** in my own measurements, CI takes about 6 minutes. Most of the time went to frontend runs (two runs of about an hour each for the goal
screens: full e2e plus screenshot sets after every change), to a rebuild round after the design critique, and to
QA waiting for the shared stack.
**How to apply:**
- Designer spec before frontend builds.
- Frontend runs targeted e2e while iterating.
- Run independent work in parallel worktrees.
- Schedule stack users back to back.
- I read the diff myself for low-risk PRs.
(Rules in docs/agent-workflow.md "Speed", PR #50.)

Owner still dislikes the colours after two redesigns ("off", "not lively", "old basic webpage").
**How to apply:** don't tweak the palette again on my own. Show the owner 2-3 clearly different directions
(screenshots) and let them pick; it's a taste call only they can make. Related: [[project-phase3-decisions]].

**Outcome (2026-12-24):** shown three directions as screenshots, the owner picked A "Forest & Lime" (deep forest band,
lime number, lime-washed page, white cards). Showing options worked where two solo redesigns hadn't.
