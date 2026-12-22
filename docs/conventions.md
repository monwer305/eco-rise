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
  alembic/             migrations (versions/)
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

## API design

- JSON everywhere; Pydantic schemas for every request and response body.
- Auth: `Authorization: Bearer <access token>` issued by auth-service.
- Roles: `eco_common.enums.UserRole`. Admin endpoints use the service's role dependency.
- Service-to-service HTTP endpoints live under `/internal/` and require `X-Internal-Secret`.
- Every service exposes a health endpoint (`/health`; auth-service uses `/status`).
- Pagination: `limit` / `offset` query params.

## Data and migrations

- UUID primary keys; `created_at` / `updated_at` timestamps; `created_by` / `updated_by` where provenance matters.
- One database per service. No cross-service foreign keys or queries.
- Every model change ships with an Alembic migration. Merged migrations are never edited.

## Events

- Exchange `eco.events`, routing key `activity.completed`, published by activity-service and
  consumed by leaderboard-service (`leaderboard_queue`).
- Consumers must tolerate duplicates and out-of-order messages.

## Commits and PRs

- Branch from `develop`: `feature/<topic>`, `fix/<topic>`, `chore/<topic>`.
- Commit messages: `<service or area>: <imperative summary>`, e.g. `activity: validate proof URLs`.
- PRs fill in the template in `.github/pull_request_template.md`.
