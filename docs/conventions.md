# Conventions

## Service layout

```
services/<name>/
  app/
    main.py            create_app() + module-level `app`
    config_utils.py    Settings model + ConfigMapper
    logging_config.py  re-exports eco_common logging
    api/routes/        FastAPI routers (one module per resource)
    core/security.py   auth dependencies
    services/          business logic and clients for other services
    models / schemas   SQLAlchemy models, Pydantic request/response models
  db/flyway.toml       Flyway settings (environments dev, test)
  db/migrations/       Flyway SQL migrations (V<n>__<description>.sql)
  tests/
  config.yml, config.ci.yml, pyproject.toml, poetry.lock
  README.md, ENDPOINTS.md (or DESIGN.md), CLAUDE.md, test.http
```

auth-service predates this layout (flat `models.py`, `schemas.py`, `auth/`, `users/`); follow the
existing structure in each service, not this template.

## Python style

- Python 3.13, `from __future__ import annotations`, type hints on new code.
- black (line length 88) and ruff with default rules; pylint errors-only in CI.
- Routers stay thin: parse input, call a function in `services/`, return a schema.
- Raise `HTTPException` with generic messages at the API edge; don't leak internals.
- Logs: every record carries `request_id` (`eco_common.request_id`, set by
  `RequestIdMiddleware` in `create_app()`). Calls to another service pass
  `**request_id_headers()` in their headers so the id follows the request.

## API design

- JSON everywhere; Pydantic schemas for every request and response body.
- Auth: `Authorization: Bearer <access token>` issued by auth-service.
- **Sessions** ([ADR 0008](adr/0008-web-session-cookie.md)): mobile apps keep the refresh token
  from the body in Keychain/Keystore; web apps send `X-Session-Mode: cookie` and never see it
  (httpOnly cookie set by the gateway). Cookies are never an authentication mechanism for API
  calls: only the gateway's `/v1/auth/refresh` and `/v1/auth/logout` read the refresh cookie, only
  with that header and an allowed `Origin` (CSRF). Every other route takes the bearer token only.
  CORS origins are an explicit list (credentials are allowed), never `*`. Logout revokes refresh
  tokens; access tokens stay valid until they expire.
- Roles: `eco_common.enums.UserRole`. Admin endpoints use the service's role dependency.
- Service-to-service HTTP endpoints live under `/internal/` and require `X-Internal-Secret`.
- Every service exposes a health endpoint (`/health`; auth-service also has `/health/ready`, which checks its database, and keeps
  `/status` as a deprecated alias).
- A readiness probe runs one check at a time, caches the result for about a second, and bounds
  connect and pool waits, not only the query: a timed-out `wait_for` leaves its thread running,
  and probes every 5 s on a dead DB starved the threadpool. It logs failures once per state
  change, with the error type only (driver messages name the host and user).
- **Errors** have one format everywhere (`eco_common.errors`, installed in each `create_app()`):
  `{"error": {"code": "not_found", "message": "..."}}`, plus `fields: [{field, message}]` for
  validation errors. Raise `HTTPException` as usual (the status picks the `code`), or
  `api_error(status, code, message)` for a more specific code. `code` is a contract (apps
  switch on it): don't change existing codes; `message` is for people.
- **Lists** return one page shape (`eco_common.pagination`): `PageParams` (`limit` 1–200,
  default 50; `offset` 0–10,000,000, `MAX_OFFSET`) and `Page[T]` = `{items, total, limit,
  offset}`. Order by something unique (add the id as a tie-breaker), or pages overlap.
- **Every integer query or paging parameter has an upper bound** well below the database's
  integer range (`le=` on the `Query`), so a huge value is a 422 `validation_error`, never a
  database error (an `offset` of 2^63 used to come back as a 500/502). On an existing `/v1`
  route the gateway spec states the bound in the description: a new schema `maximum` counts as
  a breaking change (oasdiff `request-parameter-max-set`).
- **Optional tokens** on public routes: a token that is sent but invalid is a 401 (the client's
  signal to refresh), never an anonymous answer; send none to read anonymously.
- **Versioning:** the gateway serves the public API under `/v1` (health stays at the root). Its
  `openapi.json` is the contract with the apps (their TypeScript client is generated from it):
  every `/v1` route declares its request and response bodies and its error responses with the
  docs-only models in `services/api-gateway/app/api/schemas`, which mirror the services' own
  schemas; the black-box contract check fails when a real response doesn't match. Regenerate it
  with `make openapi` after any gateway route change and commit it. CI fails a pull request that breaks it (oasdiff); a
  breaking change needs a new version (`/v2`) alongside `/v1`. The services behind the gateway
  are internal and unversioned.

## Data and migrations

- UUID primary keys; `created_at` / `updated_at` timestamps; `created_by` / `updated_by` where provenance matters.
- One database per service. No cross-service foreign keys or queries.
- Every model change ships with a Flyway migration in the same PR. Merged migrations are never
  edited; the drift test (`tests/test_schema_drift.py`) keeps models and migrations in step.
- Timestamps are `timestamptz`, stored in UTC; JSON columns are `jsonb`.
- Name indexes and constraints explicitly: `ix_`, `uq_`, `ck_`, `fk_` + table + columns.

## Events

- Exchange `eco.events`, routing key `activity.logged` (v1 envelope, [events.md](events.md)),
  published by activity-service and consumed by community-service (`leaderboard_queue`, also
  still bound to the legacy `activity.completed` until ADR 0010 step 3).
- Consumers must tolerate duplicates and out-of-order messages. Every event carries a stable
  `event_id`; consumers record it and ignore repeats (see [ADR 0004](adr/0004-idempotent-score-ledger.md)).

## Retries from clients

- Creating endpoints that apps may retry (today `POST /v1/activities/log` and `POST /v1/circles`) accept an
  optional `Idempotency-Key` header: same key and same request returns the first result with
  `Idempotent-Replayed: true`; same key, different request is `409 idempotency_key_reused`.
  Keys are scoped to the user. Read the header with `eco_common.idempotency`.

## Commits and PRs

- Branch from `develop`: `feature/<topic>`, `fix/<topic>`, `chore/<topic>`.
- Commit messages: `<service or area>: <imperative summary>`, e.g. `activity: validate proof URLs`.
- PRs fill in the template in `.github/pull_request_template.md`.
