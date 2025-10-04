# FastAPI Auth Service

Identity provider microservice that issues RS256-signed JWTs, manages user lifecycle, and exposes a minimal JWKS for downstream validation.

## Features
- User registration, login, refresh, forgot/reset password flows.
- Role-aware access control (`user`, `org_admin`, `super_admin`).
- PostgreSQL persistence with UUID primary keys and hashed refresh tokens.
- RS256 JWT signing with published `/.well-known/jwks.json` for other services.
- Bcrypt password hashing with enforced entropy policy.

## Setup
1. **Install dependencies**
   ```bash
   poetry install
   ```
   > Offline environments require updating `poetry.lock` once network access is available.

2. **Provision PostgreSQL**
   ```sql
   psql -f init.sql
   ```

3. **Bootstrap database schema and super admin**
   ```bash
   poetry run python -c "from app.bootstrap import bootstrap; bootstrap()"
   ```

4. **Generate RSA key pair** (paths must match `config.yml` / `CONFIG_FILE` values)
   ```bash
   mkdir -p keys
   openssl genrsa -out keys/private.pem 4096
   openssl rsa -in keys/private.pem -pubout -out keys/public.pem
   ```

5. **Configure settings**
   - Update `config.yml` or point `CONFIG_FILE` env var to a deployment-specific file.
   - Ensure SMTP credentials are populated if password reset emails are required.

6. **Run the service**
   ```bash
   uvicorn app.main:app --reload
   ```

## API Overview
| Method | Path | Description | Auth |
| ------ | ---- | ----------- | ---- |
| POST | `/auth/register` | Create a new user (`user` role) | Public |
| POST | `/auth/login` | Issue access & refresh tokens | Public |
| POST | `/auth/refresh` | Rotate refresh token & mint new access token | Public (refresh token) |
| POST | `/auth/forgot-password` | Send reset email (generic response) | Public |
| POST | `/auth/reset-password` | Reset password with valid reset token | Public |
| GET | `/users/me` | Fetch current user profile | Bearer access token |
| PATCH | `/users/me` | Update display name/password | Bearer access token |
| GET | `/admin/users` | List all users | `org_admin` or `super_admin` |
| PATCH | `/admin/users/{user_id}/role` | Change a user's role | `super_admin` |
| GET | `/.well-known/jwks.json` | Retrieve JWKS for token verification | Public |

## Security Defaults
- Access tokens: 15 minutes (configurable).
- Refresh tokens: 7 days (configurable) with hashed storage & rotation.
- Password policy: minimum length 8, requires mixed case, digit, and symbol.
- Tokens signed via RS256; `JWT_KEY_ID` advertised via JWKS for downstream caches.
- CORS allows localhost origins only—tighten for production deployments.

## Additional Recommendations
- Add rate limiting (e.g., Redis) to `/auth/login` and `/auth/forgot-password`.
- Store secrets in a secret manager instead of static config for production.
- Layer alembic migrations on top of the new PostgreSQL schema before release.
- Extend auditing/monitoring to capture failed auth attempts and password resets.
