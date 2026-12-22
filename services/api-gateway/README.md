# API Gateway

The single public entry point for EcoRise. It passes requests through to auth-service,
activity-service and leaderboard-service, combines them where a client needs data from several
(`/me/summary`), and shields the internal endpoints. It holds no state and never decides who
may do what: each service checks the token and the role itself.

```
client ─▶ (nginx /api/) ─▶ api-gateway ─┬─▶ auth-service         /auth, /users, /admin/users
                                        ├─▶ activity-service     /activities
                                        └─▶ leaderboard-service  /leaderboard, /admin/leaderboard
```

## Routes

Everything below is served under **`/v1`** (`/v1/auth/login`, `/v1/me/summary`, ...), except
`/health` and `/health/ready`. The full contract is [`openapi.json`](openapi.json), generated
from the code (`make openapi`) and checked in CI: a pull request that breaks it fails. Lists
return `{items, total, limit, offset}`; errors return `{"error": {"code", "message"}}`.

| Path | Method | Goes to | Auth |
| --- | --- | --- | --- |
| `/auth/register`, `/auth/login`, `/auth/refresh` | POST | auth | public |
| `/auth/forgot-password`, `/auth/reset-password` | POST | auth | public |
| `/auth/verify-email`, `/auth/verify-email/resend` | POST | auth | public |
| `/users/me` | GET, PATCH | auth | user |
| `/users/me` (`{"password"}`) | DELETE | auth (202; the rest follows, ADR 0007) | user |
| `/activities/`, `/activities/{id}` | GET | activity | public |
| `/activities/log` | POST | activity (+ leaderboard for `together`) | user |
| `/activities/my`, `/activities/my/stats` | GET | activity | user |
| `/activities/` | POST | activity | admin |
| `/activities/{id}` | PUT, DELETE | activity | admin |
| `/activities/{id}/activate?is_active=` | PATCH | activity | admin |
| `/activities/submissions` | GET | activity | admin |
| `/leaderboard/global`, `/leaderboard/monthly` (`limit`, `offset`) | GET | leaderboard | public |
| `/leaderboard/me` | GET | leaderboard | user |
| `/community/impact`, `/community/activities` (`period`, `limit`, `offset`) | GET | leaderboard | public |
| `/community/activities/{id}` (`period`) | GET | leaderboard | public; a token makes `others` leave the caller out |
| `/community/activities/{id}/cheers` | POST, DELETE | leaderboard | user |
| `/admin/users`, `/admin/users/{id}/roles` | GET, PATCH | auth | admin |
| `/admin/leaderboard/recalculate` | POST | leaderboard | super admin |
| `/me/summary` | GET | all three | user |
| `/me/export` | GET | all three (one JSON file) | user |
| `/health` | GET | none (liveness) | public |
| `/health/ready` | GET | all three health checks | public |

Not exposed on purpose: `/internal/...` (service-to-service), `/auth/verify`, JWKS.
OpenAPI docs: `http://localhost:8080/docs`.

**After logging** (`POST /v1/activities/log`), the gateway adds `together`: today's counters
for that activity from leaderboard-service (`people`, `others`, `logs`, `impact`), so the app can
say "you and 213 others did this today". It's one extra call with the caller's token and a
`TOGETHER_TIMEOUT_SECONDS` (1 s) limit; if it fails, `together` is `null` and the log still
succeeds.

The gateway passes `Idempotency-Key` down and `Idempotent-Replayed` and `Retry-After` back, so
apps can retry a log safely and show a light-limit refusal (`429 daily_limit_reached` /
`cooldown_active`) with its message.

## How requests are handled

- **Pass-through.** Method, path, query string, body and `Authorization` go downstream
  unchanged; the downstream status, body and the `Retry-After`, `WWW-Authenticate` and
  `Location` headers come back unchanged. Only routes declared here are reachable, and ids in
  paths must be UUIDs, so a crafted URL can't reach anything else.
- **Early 401.** Routes marked "user" or "admin" reject a request without a bearer token
  before calling any service. The token is still verified downstream.
- **Errors.** Downstream 4xx: passed through as is. 5xx: `502 Upstream service error`.
  Unreachable: `503`. Timeout (`REQUEST_TIMEOUT_SECONDS`): `504`. Internal URLs and stack
  traces never reach the caller.
- **`/me/summary`** calls the three services concurrently. A bad token fails the whole call;
  if only stats or rank fail, that field is `null` and named in `unavailable`.
- **`/me/export`** calls each service's export (`/users/me/export`, `/activities/my/export`,
  `/leaderboard/me/export`) with the caller's token and returns
  `{exported_at, profile, activities, community}` with `Content-Disposition: attachment;
  filename="ecorise-export.json"`. Never partial: a 401 from any service is passed on, any other
  failure is `503 export_unavailable`.
- **Connections** to each service are pooled and reused (`MAX_CONNECTIONS_PER_SERVICE`).
- **Request id.** Every request gets an `X-Request-ID` (the caller's, if it is a safe string
  of up to 128 characters, otherwise a new one). It is sent downstream, returned in the
  response, and in the gateway's one log line per request (`app.access`).
- **Client address.** The gateway sends downstream `X-Forwarded-For: <the caller's address>`,
  so auth's rate limits and audit log see real users rather than the gateway. It sends the
  address it resolved itself, never a client-supplied header. Behind a reverse proxy, set
  `FORWARDED_ALLOW_IPS` to the proxy's address so the gateway trusts that proxy's header;
  never `*` while the gateway is reachable directly.

## Configuration

`config.yml` (or `CONFIG_FILE`); every key can be overridden by an environment variable.

| Key | Default | |
| --- | --- | --- |
| `AUTH_SERVICE_URL`, `ACTIVITY_SERVICE_URL`, `LEADERBOARD_SERVICE_URL` | localhost :8000/:8004/:8005 | downstream base URLs |
| `REQUEST_TIMEOUT_SECONDS` | `10` | per downstream call |
| `MAX_CONNECTIONS_PER_SERVICE` | `100` | connection pool size |
| `AUTH_HEALTH_PATH`, `ACTIVITY_HEALTH_PATH`, `LEADERBOARD_HEALTH_PATH` | `/status`, `/health`, `/health` | used by `/health/ready` |
| `READINESS_TIMEOUT_SECONDS` | `2` | per readiness probe |
| `CORS_ALLOW_ORIGINS` | `[]` (off) | browser origins, e.g. `["http://localhost:3000"]`; env: comma-separated |

Plus uvicorn's own `FORWARDED_ALLOW_IPS` (default `127.0.0.1`), see above.

## Running

```bash
make run SERVICE=api-gateway      # http://localhost:8080, expects the services on their local ports
make stack-up                     # or the whole system in Docker, gateway on :8080
```

## Code layout

```
app/
  main.py                 create_app(): middleware, CORS, routers; lifespan closes the HTTP pools
  request_context.py      X-Request-ID + access log middleware
  api/deps.py             require_bearer
  api/routes/             one module per area: auth (+ /users), activities, leaderboard, admin,
                          gateway (/me/summary), health
  services/http_client.py ServiceClient: pooled httpx client, forward(), error mapping
  services/{auth,activity,leaderboard}.py   calls used by /me/summary
  services/registry.py    one client per service (FastAPI dependencies)
```

Adding a pass-through route is one function: declare the path (UUID-typed ids), add
`Depends(require_bearer)` if it needs a user, and `return await client.forward(request, "<downstream path>")`.

## Tests

```bash
make test SERVICE=api-gateway     # downstream services are mocked with respx
```
