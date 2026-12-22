# 0002. One database per service, shared code via a path-dependency library

- **Status:** Accepted (documents the existing design)
- **Date:** 2026-12-22

## Context
Auth, activity and leaderboard evolve at different speeds and have different data shapes.
They also need the same plumbing: config loading, logging, DB pools, rate limiting, role enums.

## Decision
- Each service is an independent Poetry project with its own PostgreSQL database and Alembic history.
- Services interact only over HTTP or RabbitMQ (`eco.events` / `activity.completed`), never via
  each other's tables or Python packages.
- Shared plumbing lives in `services/common/eco_common`, consumed as `eco-common = { path = "../common", develop = true }`.

## Consequences
- Services can be deployed, migrated and tested independently.
- Cross-service reads (e.g. the gateway's `/me/summary`) cost network calls and need failure handling.
- A change to `eco_common` affects every service at once, so all suites must run.
- Each service's Docker image must include `services/common` in its build context.
