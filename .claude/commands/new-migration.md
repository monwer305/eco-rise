---
description: Write and check a Flyway migration for a service
argument-hint: "<service> <short description>"
---

Create a migration: `$ARGUMENTS`

1. Look at `services/<service>/db/migrations/` and take the next version number. Name the file
   `V<n>__<snake_case_description>.sql`. Never edit, rename or delete an existing file that is
   already on `develop`: Flyway checksums applied migrations and refuses to run if one changed.
2. Write plain PostgreSQL. For a change to a table that already has rows:
   - new `NOT NULL` column: add it with a `DEFAULT` (or add nullable, backfill, then `SET NOT NULL`);
   - type changes: give an explicit `USING` clause;
   - name every index and constraint explicitly (`ix_<table>_<cols>`, `uq_...`, `ck_...`, `fk_...`);
   - big tables: `CREATE INDEX CONCURRENTLY` can't run inside Flyway's transaction; put it in
     its own migration with `-- flyway:executeInTransaction=false` on the first line.
3. Update the SQLAlchemy model in `app/models*` so it matches the new schema exactly.
4. Run `make test SERVICE=<service>`. It rebuilds the test database from all migrations; the
   drift test (`tests/test_schema_drift.py`) fails if the model and the schema disagree. Fix the
   model or the SQL until it passes; never change the drift test.
5. `make migrate SERVICE=<service>` applies it to the local dev database.
6. Report the file name, what it changes, and anything risky for existing data.
