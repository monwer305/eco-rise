# FastAPI Auth Service

Identity provider microservice that issues RS256-signed JWTs, manages user lifecycle, and exposes a minimal JWKS for downstream validation.

## Features
- User registration, login, refresh, forgot/reset password flows.
- Role-aware access control (`user`, `org_admin`, `super_admin`).
- PostgreSQL persistence with UUID primary keys and hashed refresh tokens.
- RS256 JWT signing with published `/.well-known/jwks.json` for other services.
- Bcrypt password hashing with enforced entropy policy.
- Rate limiting for login, forgot-password and verification emails, shared through Redis (per process without it).
- Email verification (link at registration; optional requirement at login).
- Optional AWS SSM Parameter Store integration for secret overrides.
- Audit trail for failed logins and password reset workflows.
- Data export (`GET /users/me/export`) and account deletion (`DELETE /users/me`), with an outbox
  that has activity- and community-service delete the person's data too (ADR 0007).
- App settings (units, time zone, language, notifications; preferences only for now) and a
  profile picture, re-encoded to a 256x256 WebP without metadata and stored in S3-compatible
  object storage (SeaweedFS locally), shown to others only for public people (ADR 0009).

## Setup
1. **Install dependencies**
   ```bash
   poetry install
   ```
   > Offline environments require updating `poetry.lock` once network access is available.

2. **Start PostgreSQL and apply migrations** (from the repo root; creates the database and login)
   ```bash
   make deps-up
   make migrate SERVICE=auth-service
   ```

3. **Generate keys** (from the repo root): `make keys`. Skip step 5 if you use it.

4. **Bootstrap the super admin**
   ```bash
   CONFIG_FILE=config.yml poetry run python -c "from app.bootstrap import bootstrap; bootstrap()"
   ```

5. **Generate RSA key pair** (paths must match `config.yml` / `CONFIG_FILE` values)
   ```bash
   mkdir -p keys
   openssl genrsa -out keys/private.pem 4096
   openssl rsa -in keys/private.pem -pubout -out keys/public.pem
   ```

6. **Configure settings**
   - Update `config.yml` or point `CONFIG_FILE` env var to a deployment-specific file.
   - Set `REDIS_URL` to your Redis instance to share rate limits between replicas; without it each process counts by itself and a restart forgets.
   - Ensure SMTP credentials are populated if password reset emails are required.
   - For production, set `CONFIG_SSM_PARAMETER_PATH` (and optionally `CONFIG_SSM_REGION`) so secrets are pulled from AWS Systems Manager Parameter Store. Keys should follow `/<path>/<SETTING_NAME>` naming (e.g. `/eco-rise/auth-service/POSTGRES_PASSWORD`).

7. **Run the service**
   ```bash
   CONFIG_FILE=config.yml uvicorn app.main:app --reload
   ```

## API Overview
| Method | Path | Description | Auth |
| ------ | ---- | ----------- | ---- |
| POST | `/auth/register` | Create a new user (`user` role) | Public |
| POST | `/auth/login` | Issue access & refresh tokens | Public |
| POST | `/auth/refresh` | Rotate refresh token & mint new access token | Public (refresh token) |
| POST | `/auth/logout` | End that token's session; 204 for any token | Public (refresh token) |
| POST | `/auth/logout-all` | Revoke all of the caller's refresh tokens, 204 | Bearer access token |
| POST | `/auth/forgot-password` | Send reset email (generic response) | Public |
| POST | `/auth/reset-password` | Reset password with valid reset token (each link works once) | Public |
| POST | `/auth/verify-email` | Confirm the email with the link's token | Public (verification token) |
| POST | `/auth/verify-email/resend` | Send the link again (generic response) | Public |
| GET | `/auth/password-policy` | The password rules (`min_length`, `max_bytes`, `requires`); a refused password is 400 `weak_password` | Public |
| GET | `/users/me` | Fetch current user profile (`visibility`, `email_verified`) | Bearer access token |
| PATCH | `/users/me` | Update display name, visibility, password (needs `current_password`) | Bearer access token |
| DELETE | `/users/me` | Delete the account (`{"password"}`), 202; 409 `last_super_admin` for the only super admin | Bearer access token |
| GET | `/users/me/export` | Profile, settings, picture URL and own audit events (data export) | Bearer access token |
| GET, PATCH | `/users/me/settings` | App settings (PATCH merges; unknown keys 422) | Bearer access token |
| PUT | `/users/me/avatar` | Profile picture, multipart `file` (JPEG/PNG/WebP, 2 MB) | Bearer access token |
| DELETE | `/users/me/avatar` | Remove the profile picture, 204 | Bearer access token |
| GET | `/admin/users` | List all users | `super_admin` |
| PATCH | `/admin/users/{user_id}/roles` | Change a user's role; 409 `last_super_admin` when demoting the only super admin | `super_admin` |
| POST | `/internal/users/names` | Names of active people whatever their visibility, only for people who share a circle (ADR 0013) | `X-Internal-Secret` |
| GET | `/.well-known/jwks.json` | Retrieve JWKS for token verification | Public |
| GET | `/health` | Liveness: the process is up (no dependency checked) | Public |
| GET | `/health/ready` | Readiness: 200 `{"status": "ok", "checks": {"database": "ok"}}`, 503 `degraded` when the database doesn't answer within `HEALTH_DB_TIMEOUT_SECONDS` (2 s) | Public |
| GET | `/status` | **Deprecated** alias of `/health`; use `/health` or `/health/ready` | Public |

## Profile pictures (object storage)
Settings `AVATAR_*` (`app/config_utils.py`, `docs/configuration.md`). Off unless `AVATAR_BUCKET`
and `AVATAR_PUBLIC_BASE_URL` are set (uploads then answer 503). `config.yml` points at SeaweedFS's S3 on
`localhost:8333`, which `make deps-up` doesn't start: run the full stack (`make stack-up`, which
creates the bucket and auth-service's identity) or set `AVATAR_STORAGE_ACCESS_KEY_ID` /
`AVATAR_STORAGE_SECRET_ACCESS_KEY` for your own. Tests never touch storage: the `avatar_store`
fixture is an in-memory `AvatarStorage` (`app/services/avatar_storage.py`).

## Security Defaults
- Access tokens: 15 minutes (configurable).
- Refresh tokens: 7 days (configurable) with hashed storage & rotation. A token presented again
  over `REFRESH_REUSE_GRACE_SECONDS` (30) after it was exchanged ends its session (ADR 0008).
- Password policy: minimum length 8, requires mixed case, digit, and symbol.
- Tokens signed via RS256; `JWT_KEY_ID` advertised via JWKS for downstream caches.
- CORS allows localhost origins only—tighten for production deployments.

## To Complete
- Store secrets in a secret manager instead of static config for production.
- Extend auditing/monitoring to capture failed auth attempts and password resets.

## AWS SSM Secret Overrides
- Populate your secrets under a single SSM path (e.g. `/eco-rise/auth-service/POSTGRES_PASSWORD`).
- Export `CONFIG_SSM_PARAMETER_PATH=/eco-rise/auth-service` before launching the service; `CONFIG_SSM_REGION` falls back to `AWS_REGION`/`AWS_DEFAULT_REGION` if omitted.
- Parameters are decrypted automatically (`WithDecryption=True`) so secure strings remain encrypted at rest.
- Environment variables still win over both file-based config and SSM, enabling emergency overrides without redeploying.
