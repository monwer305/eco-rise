---
name: app-web-testing
description: How to QA the Expo web app (apps/client) with Playwright in docker and which bug shapes appeared
metadata:
  type: feedback
---

- Serve `apps/client/dist` (after `make app-e2e` builds it) with `docker run --network host node:22 node e2e/serve.mjs` as `qa-static`;
  run Playwright scripts in the pinned playwright image with the repo mounted read-only and the scratchpad at /qa
  (require `/repo/apps/client/node_modules/@playwright/test`, `@axe-core/playwright`). Host has no node.
- Use absolute paths for any file a script writes: a relative `ids.json` landed in services/auth-service once.
- Lost answer simulation: `route.fetch()` then `route.abort()` (server counts it, client sees failure); outage: docker stop gateway/activity.
- Bug shapes found (2026-12-23, feature/app-logging): the `together` counters returned with a log exclude
  the caller's own log while the leaderboard consumer lags (people/impact one short, tally says "you included");
  long unbroken titles overflow list rows at 320 px; focus is lost to BODY after submit errors / success;
  required fields lack aria-required; deactivated-mid-form shows raw "Activity not found";
  schema `type: [..]` list makes activity-service 500 (dict.get on a list).
- Deleting users: `DELETE /v1/users/me` with JSON `{password}` returns 202 (not 200/204).
- Port :8081 busy (owner's container): run Playwright in a `qa-*` container with its own netns: `node e2e/serve.mjs` on 8081 plus a tiny TCP proxy localhost:8080 -> host.docker.internal:8080 (`--add-host host.docker.internal:host-gateway`), so gateway CORS (only :8081) still passes.
- Bug shapes (2026-12-23, app-visual-design): Sheet scrim `<div aria-label>` without role fails axe only after opening "How we work this out" by keyboard (axe on idle screens misses overlays); activity titles stay unique even when retired, so a lost `.dev-seed.json` makes `make seed` 409; `make seed` takes under a minute since 2026-12-25. Admin token expires in ~15 min: re-login in long runs.
- Outage tests from a Playwright container: let a host script watch a command folder, so the test can ask for a stop, a start or
  SQL. Read on-screen text with `elementFromPoint`: `innerText` includes the screens stacked behind.
- WSL sets the clock back by up to 3 s now and then: a test that expires something "now" is flaky; use a minute ago.
