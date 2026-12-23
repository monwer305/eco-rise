---
name: api-client-tooling
description: Why packages/api-client pins TypeScript 5.9, why Node runs in Docker here, and the openapi-typescript option that matters
metadata:
  type: project
---

`packages/api-client` (2026-12-22, branch feature/openapi-schemas-api-client) is generated with
openapi-typescript 7.13 + openapi-fetch 0.17, pnpm 12.30.1, vitest 5, ESLint 10.

- TypeScript is pinned at 5.9.3, not 7.x: openapi-typescript peers `typescript ^5.x` and
  typescript-eslint 8.77 peers `<6.1.0`.
  **Why:** TS 7 (the Go port) was already the npm `latest` and pnpm suggests it.
  **How to apply:** don't bump TS past what those two peers allow.
- `defaultNonNullable: false` in scripts/generate.mjs is load-bearing. Without it, every
  request-body field with a `default` (LogRequest.notes, every *Patch field) becomes required.
- Node isn't installed on the owner's host. Run pnpm in `node:22-bookworm-slim` as the host
  uid (`docker run --rm --user $(id -u):$(id -g)`, HOME on a writable mount,
  `corepack enable --install-directory <existing dir>`), with containers named `frontend-*`.
- Other agents may edit the same branch while you work: stage only your own paths.

Related: [[anonymous-placeholder]]
