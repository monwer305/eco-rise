---
description: Add a new API endpoint to a service following repo conventions
argument-hint: "<service> <METHOD /path> <what it does>"
---

Add this endpoint: `$ARGUMENTS`

Follow `CLAUDE.md`, `docs/conventions.md` and the target service's `CLAUDE.md`. Checklist:

1. Read the service's existing routers, schemas and services modules first and match their style.
2. Pydantic request/response schemas; thin router; logic in `app/services/` (or the service's equivalent).
3. Auth: decide public / user / admin / internal (`X-Internal-Secret`) and use the existing dependency.
4. If it needs new settings, follow "Adding a setting" in `docs/configuration.md`.
5. If it changes models, add a Flyway migration (see `/new-migration`) and keep the drift test passing.
6. Tests: happy path, auth failure (401/403), validation failure (422), and downstream failure if it calls another service.
7. Update the service's `README.md` / `ENDPOINTS.md` and its `test.http`.
8. If the gateway should expose it, say so and ask before changing api-gateway.
9. Run `/check <service>` and report the results.
