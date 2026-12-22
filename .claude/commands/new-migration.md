---
description: Create and review an Alembic migration for a service
argument-hint: "<service> <short description>"
---

Create a migration: `$ARGUMENTS`

1. Confirm that the model change is already in the service's models.
2. From `services/<service>/`, run `CONFIG_FILE=config.yml poetry run alembic revision --autogenerate -m "<description>"`.
   If no database is reachable, write the migration by hand from the model diff and say so.
3. Read the generated file and fix it: remove unrelated autogenerate noise, check `server_default`s for
   new non-null columns on tables that already have rows, name indexes and constraints explicitly,
   and implement `downgrade()`.
4. Keep it portable to SQLite (the tests use it), or guard dialect-specific parts.
5. Never edit an existing migration that's already on `develop`.
6. Run the service's tests and report.
