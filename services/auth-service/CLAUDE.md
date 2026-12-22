# auth-service — agent notes

Identity provider for EcoRise. Read the root `CLAUDE.md` first.

- Entry point: `app/main.py` (`create_app()`), health at `GET /status`, JWKS at `/.well-known/jwks.json`.
- Routers: `app/auth/routes.py` (`/auth/*`), `app/users/routes.py` (`/users/*` and `admin_router` → `/admin/*`).
- Auth dependencies and role checks: `app/auth/deps.py`.
- JWT signing/verification: `app/utils/jwt.py` (RS256, key paths from `JWT_PRIVATE_KEY_PATH` / `JWT_PUBLIC_KEY_PATH`).
- Password hashing and policy: `app/utils/security.py`. Rate limiting: `app/utils/rate_limiter.py`. Audit: `app/utils/audit.py`.
- Models in `app/models.py`, schemas in `app/schemas.py`, sync SQLAlchemy sessions via `app/db.py`.
- Super-admin bootstrap: `app/bootstrap.py`. `manage.py` is stale (imports names that no longer exist); don't use or extend it.
- Endpoint reference: `ENDPOINTS.md`; manual requests: `test.http`.

## Rules specific to this service
- This is the only service that signs tokens. Token claims (`sub`, `roles`, `iss`, `kid`) are a
  contract with activity-service, leaderboard-service and the gateway: changing them is a
  cross-service change and needs an ADR.
- Keep all auth failure messages generic, and keep `/auth/forgot-password` returning success
  whether or not the email exists.
- Refresh tokens are stored hashed and rotated on use; never store or log a raw token.
- Tests generate their own key pair and SQLite DB in `tests/conftest.py`; don't make tests depend on `keys/`.
- Run: `poetry run pytest` (from this directory).
