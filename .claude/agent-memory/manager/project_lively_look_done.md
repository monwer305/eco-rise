---
name: lively-look-done
description: The livelier look A+B is finished (2026-12-26); Phase 4 stays paused until the owner says go; what the last round taught about running agents
metadata:
  type: project
---

The livelier look (PRs #153-#161, then the wide band, back arrow, Log grid and closing PRs) is finished. The owner chose:
favourites in their own section on top of Log, moon or sun beside the number from 1220 px, a back arrow and no bottom
menu on the log form and after logging. Phase 4 features wait until the owner says to resume.

**Why:** the owner paused Phase 4 on 2026-12-26.
**How to apply:**
- Don't start milestones, weekly story, push notifications or the local view without a fresh yes from the owner.
- Circle's "Back" has no arrow because its approved picture has none: the arrow is opt-in.
- Three agents building at once pushed the machine's load to about 200 while the owner was using the app, and tests timed
  out. At most two building at a time, `jest --maxWorkers=4`, Playwright `--workers=4`.
- Branches built side by side: merge them into the last one and test the combination before CI does.

Related: [[feedback-speed-and-colours]], [[feedback-approved-screenshot-is-the-spec]], [[reference-isolated-stack]].
