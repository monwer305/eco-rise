---
name: architecture-direction
description: Owner adopted the architecture review (2026-12-23): order of work after the design PR, "now" items, what waits, environment-data constraints
metadata:
  type: project
---

Owner adopted the architect's review (scratch copy at the time: architecture-review.md; owner's doc
https://claude.ai/artifact/2VDHtP5stZXAG9X5WJm59k). Order after the design PR:
1. "Now" items (review §5 #1–7), grouped into PRs, architect briefs and reviews: ADR 0010 event
   envelope (draft A) + ADR 0011 service boundaries/split triggers (draft B); envelope v1 +
   docs/events.md + JSON Schema + CI check (additive, old fields kept one release); data-ownership
   map in docs/architecture.md; personal-data registry (account_deletion_steps, export from the
   same list, conformance tests, tombstone in activity-service: fixes #11, #35; ADR superseding
   parts of 0007); CI path filters; request id in every service's logs + one health contract;
   gateway BFF rules in its CLAUDE.md.
2. Community goal (architect checks where it lands against the new ADRs).
3. Release setup up to the owner's accounts.
"Before Phase 4" items (staging, leaderboard→community rename, service template, per-caller
secrets, JWKS, time zone on events, scheduled jobs, place on events) wait until after Phase 3
unless one blocks the work. Do NOT build environment-service: the owner must check data-source
licences first.

**Why:** owner worries about adding code without a sustainable design; long-term ambition is
environment data.
**How to apply:** route cross-service work through the architect; keep each PR small and on green CI.
