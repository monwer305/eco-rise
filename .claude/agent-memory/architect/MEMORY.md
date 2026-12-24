# Architect memory

- Services: auth, activity, leaderboard (community counters, cheers), gateway (aggregation, name cache). Read docs/architecture.md and the ADRs before a brief.
- Owner adopted my architecture review (2026-12-23). Do the §5 "now" items first (ADR 0010 event
  envelope, ADR 0011 boundaries/split triggers, envelope v1 + docs/events.md + schema CI check,
  data-ownership map, personal-data registry + tombstone (#11, #35), CI path filters, request ids +
  one health contract, gateway BFF rules). Then the community goal, checked against 0010/0011.
  "Before Phase 4" items wait until after Phase 3. No environment-service until the owner has
  checked data-source licences.
