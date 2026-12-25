# auth-service — agent notes

Identity provider for EcoRise. Read the root `CLAUDE.md` first.

- Entry point: `app/main.py` (`create_app()`), health in `app/health.py` (`GET /health` liveness, `GET /health/ready` checks the database; `/status` is a deprecated alias), JWKS at `/.well-known/jwks.json`.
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
  privacy lookups: name and `avatar_url` of public people; checks `X-Internal-Secret`). Privacy
  setting: `users.visibility` (ADR 0006).
- Settings and profile picture (ADR 0009): `app/user_settings.py` (Pydantic model, merge, defaults),
  `GET/PATCH /users/me/settings`, `PUT/DELETE /users/me/avatar` in `app/users/routes.py`;
  re-encoding in `app/services/avatars.py`, S3 (SeaweedFS locally) in `app/services/avatar_storage.py`.
- Account deletion and export (ADR 0007): `DELETE /users/me`, `GET /users/me/export` in
  `app/users/routes.py`; `app/services/account_deletion.py` deletes the account and runs the
  `account_deletions` outbox worker (started in the lifespan) that asks activity- and
  leaderboard-service to delete the person's data, and deletes their pictures from storage. Tests drive it with
  `process_due_deletions()`; the `downstream_services` fixture mocks those calls (no network).

## Rules specific to this service
- This is the only service that signs tokens. Token claims (`sub`, `roles`, `iss`, `kid`) are a
  contract with activity-service, leaderboard-service and the gateway: changing them is a
  cross-service change and needs an ADR.
- Keep all auth failure messages generic, and keep `/auth/forgot-password` returning success
  whether or not the email exists.
- `/internal/users/profiles` returns only public, active people: never add anonymous people's names or
  emails to it.
- `POST /internal/users/names` ignores `visibility`: only for people who share a circle (ADR 0013).
  Leaderboards must keep using `/internal/users/profiles`. Never add emails, pictures, visibility
  or roles to it, never log its ids or names, and don't tell why someone was left out.
- `/internal` routes get the secret check from the router's route class (`_SecretFirstRoute`), not
  `Depends`: FastAPI reads the body before dependencies, so bad JSON would skip the 401.
- Refresh tokens are stored hashed and rotated on use; never store or log a raw token.
- Every table holding a person's data must be covered by account deletion (deleted, or kept
  with the personal fields cleared like `audit_events`) and by `GET /users/me/export` (without
  secrets: no password or token hashes). A new table or column with a person's id must be declared
  in `PERSONAL_DATA_TABLES` (`app/personal_data.py`, ADR 0012). A new service that stores people's data needs its own
  `DELETE /internal/users/{id}` and an entry in `eco_common.personal_data` (ADR 0012): the worker
  reconciles each claimed row with that list (`account_deletion_steps`, one row per step; `after`
  orders them, activity before leaderboard), so no migration or worker code. Only 2xx is done.
  Until the old `*_done_at` columns are dropped, keep writing them for the three original steps.
- Never store or serve user-uploaded bytes without re-encoding them (`app/services/avatars.py`:
  type from the magic bytes, size and pixel caps before decoding, a new WebP from the pixels
  alone). Profile pictures and settings are personal data: covered by `GET /users/me/export` and
  by account deletion (the outbox's `avatar` step deletes `avatars/<user_id>/`). Other
  people see `avatar_url` only for public people, like the name.
- Object storage goes through the `AvatarStorage` protocol (`app/services/avatar_storage.py`);
  storage failures are `StorageUnavailable` → 503 `avatars_unavailable`, never a 500, and never
  log or return endpoint URLs or credentials. Tests use the in-memory `avatar_store` fixture.
- One-time tokens (password reset, email verification) must be bound to state that changes on
  use (reset: the `pwv` password fingerprint), checked under a row lock (`FOR UPDATE` +
  `populate_existing()`) and tested with two concurrent requests: a stateless JWT alone was
  reusable for 30 minutes (known issue #9). Every credential change (reset, password change)
  revokes the person's refresh tokens in the same transaction (`revoke_refresh_tokens`, #25).
- Changes that remove a privilege (delete, demote) go through `ensure_not_last_super_admin` and
  must leave at least one active `super_admin` (#10). Every failure on a token endpoint returns
  the same generic error, including "the account no longer exists".
- Every password field is bounded before hashing or verifying: bcrypt uses only 72 bytes and
  passlib raises past 4096 characters (that was a 502). The policy refuses more than 72 bytes and
  publishes it in `/auth/password-policy`; policy values come only from settings, never
  duplicated as schema constants. Hostile-input tests include 5000- and 100k-character values.
- Tests generate their own key pair in `tests/conftest.py` and use the Postgres test database
  (`TEST_DATABASE_URL`); don't make tests depend on `keys/`.
- Run: `make test SERVICE=auth-service` (from the repo root).
