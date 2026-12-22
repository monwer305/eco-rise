-- The model reads users.role, but the Alembic history created users.roles, so every user query
-- failed on Postgres ("column users.role does not exist"). Enum values stay lowercase;
-- the model now maps UserRole by value.
ALTER TABLE users RENAME COLUMN roles TO role;
