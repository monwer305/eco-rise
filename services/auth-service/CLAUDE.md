# auth-service — agent notes

Identity provider for EcoRise. Read the root `CLAUDE.md` first.

- Entry point: `app/main.py` (`create_app()`), health at `GET /status`, JWKS at `/.well-known/jwks.json`.
- Routers: `app/auth/routes.py` (`/auth/*`), `app/users/routes.py` (`/users/*` and `admin_router` → `/admin/*`).
- Auth dependencies and role checks: `app/auth/deps.py`.
- JWT signing/verification: `app/utils/jwt.py` (RS256, key paths from `JWT_PRIVATE_KEY_PATH` / `JWT_PUBLIC_KEY_PATH`).
- Password hashing and policy: `app/utils/security.py`. Rate limiting: `app/utils/rate_limiter.py`. Audit: `app/utils/audit.py`.
- Models in `app/models.py`, schemas in `app/schemas.py`, sync SQLAlchemy sessions via `app/db.py`.
- Super-admin bootstrap: `app/bootstrap.py` (seeds the super admin; the schema comes from Flyway).
- Migrations: `db/migrations/` (Flyway, see `/new-migration`). The `user_role` enum stores the
  lowercase `UserRole` values; the model maps it with `values_callable`, keep it that way.
- Endpoint reference: `ENDPOINTS.md`; manual requests: `test.http`.
- Internal endpoints: `app/internal/routes.py` (`/internal/users/profiles`, for leaderboard-service's
  privacy lookups; checks `X-Internal-Secret`). Privacy setting: `users.visibility` (ADR 0006).
- Account deletion and export (ADR 0007): `DELETE /users/me`, `GET /users/me/export` in
  `app/users/routes.py`; `app/services/account_deletion.py` deletes the account and runs the
  `account_deletions` outbox worker (started in the lifespan) that asks activity- and
  leaderboard-service to delete the person's data. Tests drive it with
  `process_due_deletions()`; the `downstream_services` fixture mocks those calls (no network).

## Rules specific to this service
- This is the only service that signs tokens. Token claims (`sub`, `roles`, `iss`, `kid`) are a
  contract with activity-service, leaderboard-service and the gateway: changing them is a
  cross-service change and needs an ADR.
- Keep all auth failure messages generic, and keep `/auth/forgot-password` returning success
  whether or not the email exists.
- `/internal/users/profiles` returns only public, active people: never add anonymous people's names or
  emails to it.
- Refresh tokens are stored hashed and rotated on use; never store or log a raw token.
- Every table holding a person's data must be covered by account deletion (deleted, or kept
  with the personal fields cleared like `audit_events`) and by `GET /users/me/export` (without
  secrets: no password or token hashes). A new service that stores people's data needs its own
  `DELETE /internal/users/{id}` and a step in the deletion worker, activity before leaderboard.
- Tests generate their own key pair in `tests/conftest.py` and use the Postgres test database
  (`TEST_DATABASE_URL`); don't make tests depend on `keys/`.
- Run: `make test SERVICE=auth-service` (from the repo root).
