# API Gateway

The single public entry point for EcoRise. It passes requests through to auth-service,
activity-service and community-service, combines them where a client needs data from several
(`/me/summary`), and shields the internal endpoints. It holds no state and never decides who
may do what: each service checks the token and the role itself.

```
client ─▶ (nginx /api/) ─▶ api-gateway ─┬─▶ auth-service         /auth, /users, /admin/users
                                        ├─▶ activity-service     /activities
                                        └─▶ community-service  /leaderboard, /admin/leaderboard
```

## Routes

Everything below is served under **`/v1`** (`/v1/auth/login`, `/v1/me/summary`, ...), except
`/health` and `/health/ready`. The full contract is [`openapi.json`](openapi.json), generated
from the code (`make openapi`) and checked in CI: a pull request that breaks it fails. It
describes every request and response body, the query parameters, the error statuses and the
headers that matter (`Retry-After`, `Idempotent-Replayed`, `Set-Cookie`, `X-Request-ID`), so
a typed client can be generated from it. Lists return `{items, total, limit, offset}`
(`ActivityPage`, `SubmissionPage`, ...); errors return `{"error": {"code", "message",
"fields"?}}` (`ErrorResponse`), and every operation has a `default` error response besides the
statuses with a specific meaning.

The schemas are documentation only (`app/api/schemas/`, one module per area): hand-written to
mirror the services' own, attached with `responses=` and `openapi_extra`, never used to parse or
filter a body. The gateway still forwards bodies as they came and returns the services' answers
unchanged, and query parameters are validated by the service, not here. The black-box suites
check every real response against them (contract check, `tests/blackbox/README.md`).

| Path | Method | Goes to | Auth |
| --- | --- | --- | --- |
| `/auth/register`, `/auth/login`, `/auth/refresh` | POST | auth | public (login/refresh: `X-Session-Mode: cookie` for web, below) |
| `/auth/logout` (`{refresh_token}` or the web cookie) | POST | auth (204, always) | public (the refresh token) |
| `/auth/logout-all` | POST | auth (204) | user |
| `/auth/forgot-password`, `/auth/reset-password` | POST | auth | public |
| `/auth/verify-email`, `/auth/verify-email/resend` | POST | auth | public |
| `/auth/password-policy` | GET | auth | public |
| `/users/me` | GET, PATCH | auth | user |
| `/users/me` (`{"password"}`) | DELETE | auth (202; the rest follows, ADR 0007) | user |
| `/users/me/settings` | GET, PATCH (partial, merged) | auth | user |
| `/users/me/avatar` (multipart `file`) | PUT | auth (body read and size-checked here, below) | user |
| `/users/me/avatar` | DELETE | auth (204) | user |
| `/activities/`, `/activities/{id}` | GET | activity | public |
| `/activities/log` | POST | activity (+ leaderboard for `together` and `goal_contribution`) | user |
| `/activities/my`, `/activities/my/stats` | GET | activity | user |
| `/activities/` | POST | activity | admin |
| `/activities/{id}` | PUT, DELETE | activity | admin |
| `/activities/{id}/activate?is_active=` | PATCH | activity | admin |
| `/activities/submissions` | GET | activity | super admin |
| `/leaderboard/global`, `/leaderboard/monthly` (`limit`, `offset`) | GET | leaderboard | public |
| `/leaderboard/me` | GET | leaderboard | user |
| `/community/impact` (`period`) | GET | leaderboard | public |
| `/community/activities` (`period`, `limit`, `offset`) | GET | leaderboard (+ activity names, below) | public; a token makes `others` leave the caller out and fills `cheered` |
| `/community/activities/{id}` (`period`) | GET | leaderboard (+ activity names) | public; a token makes `others` leave the caller out |
| `/community/activities/{id}/cheers` | POST, DELETE | leaderboard | user |
| `/community/goal` | GET | leaderboard (cached about 30 s, below) | public |
| `/community/recent` (`limit` 1-20, default 10) | GET | leaderboard (+ activity names; cached about 30 s, below) | public; a token is ignored |
| `/circles` | POST (`Idempotency-Key`), GET (`limit`, `offset`) | leaderboard (503 `names_unavailable` passes through) | user; 404 while circles are off (`CIRCLES_ENABLED`), like every route of theirs |
| `/circles/reportable` (`limit`, `offset`) | GET | leaderboard (`Cache-Control: no-store` passes through) | user: circles they were removed from in the last 30 days |
| `/circles/{id}` | GET, PATCH, DELETE | leaderboard | a member; PATCH and DELETE its owner |
| `/circles/{id}/members` (`limit`, `offset`), `/circles/{id}/leave` | GET, POST | leaderboard | a member |
| `/circles/{id}/pair-totals` (`{show, other_member_id}`) | PUT | leaderboard (422 when agreeing without `other_member_id`; 409 `pair_changed` if that isn't the only other member; withdrawing, `not_a_pair` unless two are in it) | a member |
| `/circles/{id}/challenges[/{challenge_id}]` (`{activity_id, target, days}`) | POST, DELETE | leaderboard (503 `activities_unavailable` passes through) | its owner; creating 10 a minute |
| `/circles/{id}/invite` | PUT, DELETE | leaderboard (`Cache-Control: no-store` passes through) | its owner |
| `/circles/invites/preview`, `/circles/join` (the code only in the body) | POST | leaderboard (503 `names_unavailable` passes through; previews are sent `no-store`) | user, 10 tries a minute |
| `/circles/{id}/members/{member_id}`, `/circles/{id}/removals[/{removal_id}]` | DELETE; GET, DELETE | leaderboard | its owner |
| `/circles/{id}/members/{member_id}/block`, `/blocks`, `/blocks/{id}` | POST; GET; DELETE | leaderboard | a member; user |
| `/circles/{id}/reports` (also `report` in the body of `leave`) | POST | leaderboard | a member, or for 30 days someone removed; 10 a minute |
| `/admin/circles/reports`, `/admin/circles/reports/{id}/handled`, `/admin/circles/{id}` | GET, POST, DELETE | leaderboard (also with circles off; the list is `no-store` and the only circles answer with user ids) | super admin |
| `/admin/users`, `/admin/users/{id}/roles` | GET, PATCH | auth | super admin |
| `/admin/leaderboard/recalculate` | POST | leaderboard | super admin |
| `/admin/community/goals`, `/admin/community/goals/{id}` | POST, PATCH | leaderboard (409 `goal_overlap` / `goal_ended`, 422 pass through) | super admin |
| `/me/summary` | GET | all three | user |
| `/me/milestones` | GET | activity (`/activities/my/milestones`), leaderboard (`/community/me/milestones`) | user |
| `/me/story` | GET | leaderboard (`/community/me/story`) + activity names | user |
| `/me/export` | GET | all three (one JSON file) | user |
| `/me/favourites` (PUT: `{activity_ids}`, at most 12) | GET, PUT | activity (`/activities/my/favourites`) | user |
| `/me/cheers` (`days`, `limit`, `offset`) | GET | leaderboard (`/community/me/cheers`) + activity names | user |
| `/health` | GET | none (liveness) | public |
| `/health/ready` | GET | all three health checks | public |

Not exposed on purpose: `/internal/...` (service-to-service), `/auth/verify`, JWKS.
On the public routes that take an optional token (`/community/activities[/{id}]`), a token that is
sent but invalid is a 401 `unauthorized` (the app's signal to refresh); send none to read anonymously.
OpenAPI docs: `http://localhost:8080/docs`.

**After logging** (`POST /v1/activities/log`), the gateway adds `together`: today's counters
for that activity, so the app can say "you and 213 others did this today". The leaderboard gets
the log a moment later (outbox, RabbitMQ), so its own totals may or may not include it yet;
instead the gateway (`app/services/together.py`) takes everyone else from community-service
(`others`, `others_logs`, `others_impact`, the same either way) and adds the caller's own day for
the activity, which activity-service returns with the log (`today`: `{day, logs, impact}`):
`people = others + 1`, `logs = others_logs + today.logs`, `impact = others_impact + today.impact`,
and `includes_this_log: true`. While community-service doesn't show the activity's amounts
(`amounts_shown` false, fewer than three people: ADR 0016), only the people are added up: `logs` is
their number and `impact` empty. The caller's log never makes amounts, or a metric that was left out, appear. A second log the same day still counts the person once. If the
pieces don't fit (different UTC days around midnight, an older service), `together` is the
leaderboard's counters as they are with `includes_this_log: false`. It's one extra call with the
caller's token and a `TOGETHER_TIMEOUT_SECONDS` (1 s) limit; if it fails, `together` is `null`
and the log still succeeds.

**The community goal** (`app/services/community_goal.py`). `GET /v1/community/goal` is the same
for everyone, so the gateway keeps one copy of community-service's answer for
`COMMUNITY_GOAL_TTL_SECONDS` (30 s), in memory only (lost on a restart; no token or query is
part of it). Only one request fetches at a time; with an expired copy the others answer with it
meanwhile; that is the only time an expired copy is served: when the refetch fails, that request
gets the error and the copy isn't used for later ones. Errors map as usual and are never kept.
The copy is per gateway instance (`infra/k8s` runs one replica today): a successful
`POST`/`PATCH /v1/admin/community/goals` drops this instance's copy, so the next read through it
shows the change; other instances show it within 30 s. A new log gets `goal_contribution`:
`{goal_id, metric, amount}`, the log's own impact in the metric of the goal covering its UTC day
(`amount` 0 when it has none in that metric), or `null` when no goal covers the day (also an ended
goal still on show) or the goal is unavailable. It uses the kept copy (no call); without one it
makes one fetch, in parallel with `together`, bounded by `GOAL_CONTRIBUTION_TIMEOUT_SECONDS`
(1 s). The gateway never adds the log to the goal's `progress`: community-service counts it once
its event arrives.

**Recent activity** (`app/services/community_recent.py`). `GET /v1/community/recent` is
community-service's groups (`{activity_id, people, window}`, `last_hour` first, then
`earlier`), the same for everyone: the gateway checks `limit` itself (1-20, else 422) and keeps
one copy of the longest list (`limit=20`, no token sent) for `COMMUNITY_RECENT_TTL_SECONDS` (30 s),
in memory only, answering each `limit` with the first items of it (what the service itself
returns for that `limit`); `total` is the number of items, `offset` 0. Only one request fetches
at a time; with an expired copy the others answer with it meanwhile. Errors map as usual
(5xx and an unknown shape 502, unreachable 503, timeout 504, 4xx pass through) and are never
kept as an answer; for 2 s after one, requests get the expired copy if any, else the same error,
so an outage costs one upstream call per 2 s. Each group is rebuilt from `activity_id`, `people`
and `window` only (each checked): a field leaderboard adds later doesn't reach `/v1`. Each item gets `title` and `category` per request from the activity names below (null
when not listed); items are never dropped or reordered because of them.

**Activity names in the community feed.** community-service counts activities by id only;
the gateway adds each item's `title` and `category` to `/community/activities` and
`/community/activities/{id}` (null when the activity is no longer listed) from activity-service's
public catalogue, cached in memory (`app/services/activity_names.py`): one catalogue read
(`GET /activities/?limit=200`, more pages only for a bigger catalogue, at most
`ACTIVITY_NAMES_MAX`) every `ACTIVITY_NAMES_TTL_SECONDS` (60 s), with its own
`ACTIVITY_NAMES_TIMEOUT_SECONDS` (2 s); never a call per row. An id it doesn't know yet (an
activity created a moment ago) refreshes early, at most every 5 s; an id still unknown after a
read (deactivated, deleted, or made up) is remembered and never triggers an early read again.
Once names are loaded, no request waits for a refresh: one request reads the catalogue, the
others answer at once with the names they have. If the catalogue can't be read, the last
names stay (or names are null); the feed itself never fails because of them.
Errors from community-service pass through untouched.

The gateway passes `Idempotency-Key` down and `Idempotent-Replayed` and `Retry-After` back, so
apps can retry a log safely and show a light-limit refusal (`429 daily_limit_reached` /
`cooldown_active`) with its message.

## Sessions on web and mobile

Login returns a short-lived access token (15 min) and a refresh token (7 days, rotated on every
refresh: the old one stops working). Where the refresh token lives depends on the platform
([ADR 0008](../../docs/adr/0008-web-session-cookie.md)):

**Mobile (and any non-browser client): in the body, in secure storage.** Unchanged:
`POST /v1/auth/login` and `/v1/auth/refresh` return `{access_token, refresh_token, token_type}`.
Keep the refresh token in the iOS Keychain / Android Keystore (Expo: `expo-secure-store`), never
in AsyncStorage or plain files; keep the access token in memory. Refresh with
`{"refresh_token": ...}` and store the new one each time.

**Web: in an httpOnly cookie, never visible to JavaScript.** Send `X-Session-Mode: cookie` on
login, refresh and logout, with credentials (`fetch(url, {credentials: "include", headers:
{"X-Session-Mode": "cookie"}})`), from an origin listed in `CORS_ALLOW_ORIGINS`.

- Login / refresh: on a 200 the gateway moves `refresh_token` out of the body into
  `Set-Cookie: ecorise_refresh=...; HttpOnly; Secure; SameSite=Strict; Path=/v1/auth; Max-Age=<the
  token's remaining lifetime>` (+ `Domain` if `REFRESH_COOKIE_DOMAIN` is set). The body is
  `{access_token, token_type}`. Keep the access token in memory and refresh on page load.
- Refresh with an empty body: the gateway sends the cookie's token to auth-service and sets the
  rotated one. A token in the body wins (so a mobile client sending both still works). No
  cookie, or auth-service's 401: a generic 401 that leaves the cookie as it is (another tab may
  have just rotated it; only logout clears it).
- **Refresh once at a time across tabs.** Every refresh rotates the token, so two tabs refreshing
  with the same cookie race: one wins, the other gets a 401. Make refresh single-flight (e.g.
  `navigator.locks.request("ecorise-refresh", ...)`, or one tab refreshes and shares the access
  token over a `BroadcastChannel`), and on a 401 try once more before treating the user as
  logged out (the winner's new cookie is used then).
- Max-Age is read from the token's `exp` claim, decoded without verifying (it only sizes the
  cookie; auth-service checks the token); if it can't be read, `REFRESH_COOKIE_MAX_AGE_SECONDS`.
- `SameSite=Strict` means the web app must be on the same site as the gateway (e.g.
  `app.ecorise.org` and `api.ecorise.org`, or `localhost:8081` and `localhost:8080`).
- `CORS_ALLOW_ORIGINS` entries are exact origins, `scheme://host[:port]` in lowercase with no path
  or trailing slash (as an env var: comma-separated, no brackets or quotes); anything else, or
  `*`, stops the gateway at startup. A web app served from the gateway's own origin must list
  that origin too: browsers send `Origin` on same-origin POSTs.
- Behind the nginx front door (`/api/...`, which strips `/api`) the browser sees the auth routes
  at `/api/v1/auth`, so nginx rewrites the cookie path (`proxy_cookie_path /v1/auth
  /api/v1/auth`, `services/nginx/nginx.conf`). Any other proxy that changes the prefix must do
  the same, or the browser never sends the cookie back.
- CSRF: the cookie is read only by `/v1/auth/refresh` and `/v1/auth/logout`, only with the
  `X-Session-Mode: cookie` header (a custom header forces a CORS preflight, which other origins
  fail), and a request whose `Origin` isn't in `CORS_ALLOW_ORIGINS` is `403 csrf_rejected` (with
  CORS off, any `Origin` is). Without the header the cookie is ignored.

**Logout (all platforms).** `POST /v1/auth/logout` revokes this session's refresh token: the
body's `{refresh_token}`, or with the header the cookie's. 204 for any token (an unknown,
invalid or already revoked one too); in body mode a body without `refresh_token` is auth's 422,
and auth-service failures are the usual 5xx. Every answer but a 403 `csrf_rejected` or a 5xx
clears the cookie (`Max-Age=0`, same path and domain). `POST /v1/auth/logout-all` (bearer) revokes all of the person's refresh tokens, on every
device, and clears this browser's cookie. Access tokens already issued stay valid until they
expire (at most 15 minutes): drop yours from memory.

## Profile pictures

`PUT /v1/users/me/avatar` takes `multipart/form-data` with the picture in a field named `file`
(JPEG, PNG or WebP, at most 2 MB; auth-service checks and re-encodes it, ADR 0009). The gateway
reads the body itself and answers `413 payload_too_large` as soon as it passes
`AVATAR_UPLOAD_MAX_BYTES` (2.25 MiB: the picture plus multipart framing), from the declared
`Content-Length` or while it streams, without calling auth-service. Otherwise the bytes and the
`Content-Type` (with its boundary) go to auth-service unchanged. auth-service's
`503 avatars_unavailable` (picture storage down) and `503 avatars_busy` (too many pictures being
processed; `Retry-After`) pass through as is, so apps can say "try later"; any other 5xx, also a
503 with another code, is the usual 502. 429 (`rate_limited`, 10 uploads an hour per person) and
422 for a malformed multipart body come from auth-service like every 4xx. The answer is the profile with `avatar_url`, a public URL
served by object storage (not by the gateway). nginx and the ingress allow 3 MB on this path
only, 1 MB elsewhere.

## How requests are handled

- **Pass-through.** Method, path, query string, body and `Authorization` go downstream
  unchanged; the downstream status, body and the `Retry-After`, `WWW-Authenticate` and
  `Location` headers come back unchanged. Only routes declared here are reachable, and ids in
  paths must be UUIDs, so a crafted URL can't reach anything else.
- **Early 401.** Routes marked "user" or "admin" reject a request without a bearer token
  before calling any service. The token is still verified downstream.
- **Errors.** Downstream 4xx: passed through as is. 5xx: `502 Upstream service error`, except
  auth-service's own `503 avatars_unavailable` / `avatars_busy` on `PUT`/`DELETE /users/me/avatar`,
  passed through as is (only a 503 with one of those codes in the shared format; see
  "Profile pictures").
  Unreachable: `503`. Timeout (`REQUEST_TIMEOUT_SECONDS`): `504`. Internal URLs and stack
  traces never reach the caller.
- **`/me/summary`** calls the three services concurrently. A bad token fails the whole call;
  if only stats or rank fail, that field is `null` and named in `unavailable`.
- **`/me/milestones`** (ADR 0014) calls activity-service (`weeks`, `personal`) and community-service
  (`shared`) concurrently; a part that fails (or answers 200 with something else) is `null` and named in
  `unavailable`. Sent with `Cache-Control: no-store`. A 401 from
  activity-service is the answer; a 401 only from community-service just makes `shared` unavailable.
  If both fail: community-service's 401 if it gave one, else activity-service's error.
- **`/me/story`** (ADR 0015) is community-service's answer with each activity's `title` and `category` from
  the names cache (null when it isn't listed or the catalogue can't be read), sent with `Cache-Control:
  no-store`. An error of community-service is the answer; a 200 that isn't a story is a 502, and a field
  the schema doesn't have is left out.
- **`/me/export`** calls the export of every entry in the shared personal-data registry
  (`eco_common.personal_data.PERSONAL_DATA_SERVICES`, ADR 0012: today `/users/me/export`,
  `/activities/my/export`, `/leaderboard/me/export`) with the caller's token, puts each answer
  under the entry's `export_key`, and returns
  `{exported_at, profile, activities, community}` with `Content-Disposition: attachment;
  filename="ecorise-export.json"`. Never partial: a 401 from any service is passed on, any other
  failure is `503 export_unavailable`.
- **Connections** to each service are pooled and reused (`MAX_CONNECTIONS_PER_SERVICE`); idle
  ones are closed after `UPSTREAM_KEEPALIVE_EXPIRY_SECONDS`, below uvicorn's 5 s keep-alive. A
  call is retried once, any method, only when the upstream almost certainly hasn't processed it
  (uvicorn only closes idle connections): the connect failed, or a reused connection was closed
  before any response ("Server disconnected without sending a response"). A rare crash
  mid-request on a reused connection looks the same and is retried too. Timeouts, other errors
  and every HTTP response are never retried.
- **Request id.** Every request gets an `X-Request-ID` (the caller's, if it is a safe string
  of up to 128 characters, otherwise a new one). It is sent downstream, returned in the
  response, and on every log record (`request_id`); the rule and the id are shared with the
  backend services (`eco_common.request_id`), which log and forward it too.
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
| `UPSTREAM_KEEPALIVE_EXPIRY_SECONDS` | `2` | idle pooled connections closed after this (below uvicorn's 5 s) |
| `AUTH_HEALTH_PATH`, `ACTIVITY_HEALTH_PATH`, `LEADERBOARD_HEALTH_PATH` | `/health/ready`, `/health`, `/health` | used by `/health/ready` (auth's readiness checks its database) |
| `READINESS_TIMEOUT_SECONDS` | `2` | per readiness probe |
| `MAX_BODY_BYTES` | `1048576` (1 MiB) | largest body of every other request; 413 `body_too_large` above |
| `AVATAR_UPLOAD_MAX_BYTES` | `2359296` (2.25 MiB) | largest `PUT /v1/users/me/avatar` body; 413 above, auth-service not called |
| `CORS_ALLOW_ORIGINS` | `[]` (off) | exact browser origins (`scheme://host[:port]`, lowercase, no path), e.g. `["http://localhost:8081"]`; env: comma-separated, no brackets. Credentials (cookies) are allowed, so `"*"` or a malformed entry stops startup |
| `REFRESH_COOKIE_NAME` | `ecorise_refresh` | the web session cookie |
| `REFRESH_COOKIE_SECURE` | `true` | `false` only for a local http stack (the Docker stack sets it) |
| `REFRESH_COOKIE_DOMAIN` | none (host-only) | set only to share the cookie across subdomains |
| `REFRESH_COOKIE_MAX_AGE_SECONDS` | `604800` (7 days) | Max-Age when the token's `exp` can't be read |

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
  api/session_cookie.py   web sessions: X-Session-Mode, the refresh cookie, origin check
  api/schemas/            docs-only OpenAPI models: auth, activities, community, gateway,
                          errors, params (query); _openapi.py adds them to the spec
  api/routes/             one module per area: auth (+ /users), activities, leaderboard, admin,
                          gateway (/me/...), health
  services/http_client.py ServiceClient: pooled httpx client, forward(), error mapping
  services/{auth,activity,leaderboard}.py   calls used by /me/summary
  services/registry.py    one client per service (FastAPI dependencies)
```

Adding a pass-through route is one function: declare the path (UUID-typed ids), add
`Depends(require_bearer)` if it needs a user, describe its bodies (`openapi_extra=json_body(...)`,
`responses=responses(...)`, see `CLAUDE.md`) and `return await client.forward(request, "<downstream path>")`.

## Tests

```bash
make test SERVICE=api-gateway     # downstream services are mocked with respx
```
