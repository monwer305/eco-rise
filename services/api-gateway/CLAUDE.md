# api-gateway — agent notes

The single public entry point over auth, activity and leaderboard. Read the root `CLAUDE.md`
first; the full route table and behaviour are in `README.md`.

- Entry point: `app/main.py` (`create_app()`); liveness `GET /health`, readiness `GET /health/ready`.
- Routes: `app/api/routes/` — `auth.py` (also `/users/me`), `activities.py` (catalogue, logs,
  activity admin), `leaderboard.py`, `admin.py` (auth and leaderboard admin), `gateway.py`
  (`/me/summary`, `/me/export`), `health.py`.
- Downstream calls: `ServiceClient` in `app/services/http_client.py` (pooled client, `forward()`,
  `upstream_error()`); one instance per service from `app/services/registry.py`.
- Request id and access log: `app/request_context.py`.

## Rules specific to this service
- The gateway is a backend-for-frontend with limits (ADR 0011). It owns no data: no database,
  no authorization decisions (downstream services check tokens and roles). It may combine reads
  from several services, add display-only data (activity names), and keep caches that are safe
  to lose on a restart. It must not:
  - write to more than one service in one request;
  - compute anything that needs consistency: the owning service returns the numbers and the
    gateway only combines them (the `together` sum below is the limit);
  - filter, sort or paginate by a field it added: that moves into the owning service (e.g.
    hiding retired activities from the community feed);
  - hand-list "every service" for a fan-out (export): use the one shared list once it exists.
  When a change needs more than this, it belongs in a service: ask the architect.
- Expose routes explicitly, one function each. Never add a catch-all proxy route, and never
  expose `/internal/...` or `/auth/verify`. Type path ids as `UUID`.
- Fixed paths must be declared before `/{id}` paths in the same router (FastAPI matches in order).
- Forward the caller's `Authorization` header unchanged; don't re-sign or decode-and-trust tokens.
- Set `X-Forwarded-For` only to `request.client.host`; never pass a client-supplied one through.
- Map downstream failures without leaking internal URLs or stack traces (5xx → 502,
  unreachable → 503, timeout → 504; 4xx pass through).
  Exceptions: `PUT`/`DELETE /v1/users/me/avatar` pass auth-service's own
  `503 avatars_unavailable` and `503 avatars_busy` through unchanged
  (`forward(..., pass_through_503=AVATAR_503_CODES)`: only a 503 whose `eco_common.errors` body
  has one of those codes), so apps can tell "pictures unavailable, try later" from a broken
  gateway. Starting, previewing and joining a circle pass `503 names_unavailable` through in the same way, and
  starting a challenge `503 activities_unavailable`. Don't extend it to other routes or codes without a reason.
- Circle invite codes travel only in a request body, never in a path or query (they'd reach access logs).
- The refresh cookie (`app/api/session_cookie.py`, ADR 0008) is read only by the auth session
  routes (`/auth/refresh`, `/auth/logout`), only with `X-Session-Mode: cookie` and after
  `check_origin()`. Never read cookies anywhere else, and never forward them downstream.
  `CORS_ALLOW_ORIGINS` allows credentials, so it must stay an explicit list (no `"*"`).
- **openapi.json describes every body.** Every new or changed `/v1` route declares its request
  body (`openapi_extra=json_body(Model)`), its responses (`responses=responses(status, Model,
  "...", errors)`: the success, the error statuses with a specific meaning, and `default`) and
  any query parameters the service reads (`app/api/schemas/params.py`), with the models in
  `app/api/schemas/` (one module per area). They are docs only: never a body parameter or
  `response_model` (they would validate, filter and change status codes), and they mirror the
  service's own schema exactly (required fields, types, enums, limits, nullability; no
  `additionalProperties: false` on responses). Component names become TypeScript type names:
  short, no `Page_X_` (subclass `Page[X]` as `XPage`). Run `make openapi` and commit
  `openapi.json`; the black-box contract check (`tests/blackbox/bbt/contract.py`) fails when a
  real response doesn't match, so run `make blackbox` after changing a schema.
  A request field is required only if every mode of the route needs it (`refresh_token` is
  absent in cookie mode): cover each mode with a 2xx black-box step that sends the body as
  `json`, so the contract check validates the request. After `make openapi`, run
  `make api-client` and commit `packages/api-client/src/schema.ts` too (CI checks it).
  A new field in a service's answer ships with its gateway schema, `openapi.json` and the client in the same PR.
- A cache keyed on ids from another service (the community feed's activity names) keeps a
  negative set for ids it couldn't resolve, so they don't force refreshes, and never makes a
  request wait for a refresh when it already has stale data: review found both.
- Counters returned with a write (a new log's `together`) must include that write however soon
  after it they are read: combine "everyone but the caller" with the caller's own synchronous
  numbers, never rely on an asynchronous consumer having caught up (QA saw them lag, PR 2b).
- Tests mock downstream services with `respx`; never call real services. The `app` fixture
  closes the pooled clients after each test. Run `make test SERVICE=api-gateway`.
