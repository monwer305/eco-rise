---
name: reference-isolated-stack
description: Run a branch's full stack next to the owner's, without touching their dev database or containers
metadata:
  type: reference
---

Use this when a branch has a migration but can't merge soon: applying it to the shared dev database makes `make stack-up` from develop
fail on a migration it doesn't know. From the branch's worktree: `make keys`, then
`GATEWAY_PORT=127.0.0.1:18080 SEAWEEDFS_S3_PORT=18333 docker compose -p qa-<name> -f docker-compose.yml -f <override> up -d --build --wait`,
with an override that sets `ports: !reset []` for `rabbitmq` and `smtp`. Then `BBT_BASE_URL=http://localhost:18080 make blackbox`.
Give SeaweedFS its own port rather than none: picture URLs otherwise point at the owner's stack and that suite fails.
Afterwards: the same command with `down -v --rmi local`.
Never run the suites from a worktree where an agent is still working: a branch switch removed a suite file mid-run and the whole
run was lost (2026-12-25). Give the agent its own worktree. Try an outage on this stack's own containers, and check that the
healthy case answers 200 first: a wrong path gave 404 before and after and looked like "no difference".
