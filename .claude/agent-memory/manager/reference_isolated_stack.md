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
