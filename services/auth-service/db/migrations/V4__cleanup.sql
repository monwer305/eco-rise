-- uq_refresh_jti already enforces uniqueness on jti; this second unique index was redundant.
DROP INDEX IF EXISTS ix_refresh_tokens_jti;

-- Left behind on databases that were created with Alembic and adopted via `flyway baseline`.
DROP TABLE IF EXISTS alembic_version;
