# 0003. Use Flyway for database migrations, and test on Postgres

- **Status:** Accepted
- **Date:** 2026-12-22
- **Supersedes:** the "Alembic history" part of [0002](0002-service-per-database-and-shared-lib.md)

## Context
Each service had an Alembic history, but nothing checked that it produced the schema the
SQLAlchemy models expect, and tests built their schema from the models with `create_all` on
SQLite. All three services had drifted. auth-service was broken on Postgres: the migrations
created `users.roles` while the model maps `role`, so register and login returned 500, and the
tests (SQLite, built from the models) passed regardless.

The team wants versioned plain-SQL migrations that anyone can read and review, the same in
every service whatever its language later.

## Decision
- **Flyway (OSS, run from the `flyway/flyway:11` Docker image)** owns every service's schema.
  Migrations are `services/<svc>/db/migrations/V<n>__<description>.sql`, applied in order and
  recorded in `flyway_schema_history`. Merged migrations are never edited. Each service's
  `db/flyway.toml` holds the settings and a `dev` and `test` environment; the Makefile, Docker
  Compose and CI all use it.
- `V1__baseline.sql` reproduces the last Alembic head exactly (checked with `pg_dump` diffs), so
  existing databases are adopted with `flyway baseline -baselineVersion=1`, not rebuilt.
- **Tests run on Postgres**, on a database `make test` / CI build with Flyway. Nothing calls
  `create_all`.
- **A drift test per service** compares the models with the migrated schema (Alembic's
  comparator via `eco_common.testing.schema_diff`). Alembic stays as a dev-only dependency for
  this, never to run migrations.

## Alternatives considered
- **Stay on Alembic, add `alembic check` to CI.** Keeps autogenerate. Rejected by the team in
  favour of reviewable SQL that doesn't depend on Python; the drift test keeps the main benefit.
- **Sqitch.** Revert and verify scripts per change, but three files per change and a Perl
  toolchain; the dependency graph isn't needed for these schemas.

## Consequences
- Schema changes are written by hand in SQL, and the model must be updated to match; the drift
  test fails the build if they disagree.
- Rollback means a new forward migration (Flyway OSS has no undo).
- Running tests needs Docker (`make deps-up`); CI uses a Postgres service container.
- Postgres-only features are allowed (JSONB, `ON CONFLICT`, `timestamptz`, partial indexes).
