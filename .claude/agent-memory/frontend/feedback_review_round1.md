---
name: review-round1-rules
description: Rules the reviewer/security/QA round on PR 1 (app foundation, 2026-12-23) asked for; apply to every new app screen and session change
metadata:
  type: feedback
---

Review round 1 of feature/app-foundation found no blockers but asked for these, now in
docs/frontend-guidelines.md; build them in from the start next time:

- One-time tokens from emailed links: take into state on first render, strip from route and
  address bar; `<meta name="referrer" content="no-referrer">`; emailed links are https app links.
- Before refreshing on a 401, compare the token the request used with the current one; web
  retries a refused refresh only after waiting on another tab's lock; lock waits time out.
- Timeouts cover the body. Fake-timer tests restore real timers in afterEach.
- Custom radio groups: ARIA radio pattern (one Tab stop, arrows, Space).
- Overlays make what's behind them inert; don't redirect while the session is restoring.
- Say a 429 wait once; "offline" only when the device says so, else "can't reach EcoRise".
- Production builds fail without an https API URL; personal files on device use random names
  and are cleaned at launch.

**Why:** security (token leakage, refresh-token rotation loss) and QA/a11y findings.
**How to apply:** check this list before handing back any app PR. Related: [[app-stack-gotchas]]
