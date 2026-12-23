# @ecorise/api-client

A typed TypeScript client for the EcoRise gateway's public `/v1` API, for the apps (Phase 3):
iOS, Android and web.

- `src/schema.ts` is **generated** from [`services/api-gateway/openapi.json`](../../services/api-gateway/openapi.json)
  by [openapi-typescript](https://openapi-ts.dev/) and committed. Never edit it by hand.
- At runtime it is [openapi-fetch](https://openapi-ts.dev/openapi-fetch/) (a few kB, built on
  `fetch`; works in browsers, React Native / Expo and Node 22), plus a thin hand-written layer
  (`src/client.ts`, `src/errors.ts`, `src/idempotency.ts`, `src/types.ts`).
- It keeps no state. **Storing and refreshing tokens is the app's job** (Phase 3): access token
  in memory only; on mobile the refresh token in `expo-secure-store`; on web the gateway's
  httpOnly cookie, with refresh single-flight across tabs and one retry on 401
  ([ADR 0008](../../docs/adr/0008-web-session-cookie.md), `docs/frontend-guidelines.md` section 2).

**Rule: never hand-write a request or response shape.** Use the generated types (`Schemas["X"]`
or the aliases exported here). When the API changes: change the gateway, run `make openapi`,
then regenerate this client and commit both.

## Regenerating

```bash
pnpm --filter @ecorise/api-client generate         # writes src/schema.ts from openapi.json
pnpm --filter @ecorise/api-client check-generated  # fails if src/schema.ts is out of date (CI runs this)
```

(`make api-client` will wrap the same commands.) The output is deterministic; one generator
option is set on purpose: `defaultNonNullable: false`, so a body field with a server default
that isn't `required` (e.g. `LogRequest.notes`, every `*Patch` field) stays optional.

## Scripts

| Script | What it does |
| --- | --- |
| `generate` / `check-generated` | above |
| `typecheck` | `tsc --noEmit`, strict, over `src/` and `test/` (includes the compile-time checks in `test/types.check.ts`) |
| `lint` | ESLint with typescript-eslint `strictTypeChecked` (the generated file is skipped) |
| `test` | Vitest, with a mock `fetch` (no network) |
| `build` | ESM + `.d.ts` into `dist/` (git-ignored) |

From the repo root, `pnpm typecheck` / `lint` / `test` / `build` / `check-generated` run them in
every workspace package.

## Usage

### Creating a client

```ts
import { createApiClient } from "@ecorise/api-client";

let accessToken: string | null = null; // in memory only

const api = createApiClient({
  baseUrl: "http://localhost:8080",      // the gateway, without /v1 (behind nginx: https://host/api)
  getAccessToken: () => accessToken,      // sent as Authorization: Bearer (may return a Promise)
  sessionMode: "token",                   // mobile (default); "cookie" on web
});
```

**`refresh_token` is optional in the types, but not in token mode.** The generated
`RefreshRequest` and `LogoutRequest` mark `refresh_token` optional (and the body itself) because
cookie mode leaves it out: the gateway reads the cookie instead. In token mode (mobile) you must
send `{ refresh_token }` on `/v1/auth/refresh` and `/v1/auth/logout`, or the answer is a 422
`validation_error`; the compiler won't catch a missing one.

Every call is typed from the spec and resolves to `{ data, error, response }`: `data` for a 2xx,
`error` (the `ErrorResponse` body) otherwise. A network failure or timeout rejects, as `fetch`
does: catch it and show the offline/timeout state.

```ts
const { data, error } = await api.GET("/v1/activities/", { params: { query: { limit: 20, offset: 0 } } });
const { data: impact } = await api.GET("/v1/community/impact", { params: { query: { period: "today" } } });
const { data: one } = await api.GET("/v1/activities/{activity_id}", { params: { path: { activity_id: id } } });
```

### Logging in (mobile: tokens in the body)

```ts
import * as SecureStore from "expo-secure-store";

const { data, error } = await api.POST("/v1/auth/login", { body: { email, password } });
if (data) {
  accessToken = data.access_token;
  if (data.refresh_token) await SecureStore.setItemAsync("refresh_token", data.refresh_token);
}

// Refresh: send the stored token, store the rotated one.
const refreshed = await api.POST("/v1/auth/refresh", { body: { refresh_token: stored } });
```

### Web: cookie mode

```ts
const api = createApiClient({ baseUrl: "https://api.ecorise.example", getAccessToken, sessionMode: "cookie" });

await api.POST("/v1/auth/login", { body: { email, password } }); // body: {access_token, token_type}
await api.POST("/v1/auth/refresh");                               // no body: the cookie is used
await api.POST("/v1/auth/logout");                                // revokes and clears the cookie
```

In cookie mode the client adds `X-Session-Mode: cookie` and `credentials: "include"` on
`/v1/auth/login`, `/v1/auth/refresh` and `/v1/auth/logout`, and `credentials: "include"` on
`/v1/auth/logout-all` (its answer clears the cookie). Nothing else sends credentials. The web
app's origin must be in the gateway's `CORS_ALLOW_ORIGINS`, on the same site as the gateway.

### Logging an activity, with an idempotency key

```ts
import { newIdempotencyKey } from "@ecorise/api-client";

// Make the key when the person taps "log"; keep it with the pending log and reuse it on retry
// (and in the offline queue), so the activity is never counted twice.
const key = newIdempotencyKey();

const { data, error, response } = await api.POST("/v1/activities/log", {
  params: { header: { "Idempotency-Key": key } },
  body: { activity_id, attributes: { distance_km: 12 } },
});
if (data?.together?.others != null) {
  // "You and 213 others did this today"
}
const replayed = response.headers.get("Idempotent-Replayed") === "true"; // a retry returned the first log
```

`newIdempotencyKey()` uses `crypto.randomUUID()` (browsers, Node 22). React Native may not have
it: pass a generator, e.g. `newIdempotencyKey(() => Crypto.randomUUID())` with `expo-crypto`.
It throws rather than fall back to a weak random value.

### Handling errors

Errors are `{"error": {"code", "message", "fields"?}}`. Branch on `code` (stable); `message` is
safe to show for 4xx; never show the raw text of a 5xx.

```ts
import { errorCode, fieldErrors, retryAfterSeconds } from "@ecorise/api-client";

const { data, error, response } = await api.POST("/v1/activities/log", { params, body });
switch (errorCode(error)) {
  case undefined:
    break; // success
  case "daily_limit_reached":
  case "cooldown_active": {
    // 429: a kind message to show as is, and when to try again
    const wait = retryAfterSeconds(response); // seconds, or undefined
    showLimit(error?.error.message, wait);
    break;
  }
  case "validation_error":
    setFieldErrors(fieldErrors(error)); // { email: "...", "query.limit": "..." } ("body." prefix dropped)
    break;
  case "unauthorized":
    // refresh once, then retry; still 401: signed out
    break;
  default:
    showGenericError(response.status >= 500); // 502 bad_gateway, 503, 504 gateway_timeout ...
}
```

- `isApiError(x)` narrows any value to `ApiError` (the spec's `ErrorResponse`).
- `retryAfterSeconds(responseOrHeaders, now?)` reads both forms of `Retry-After`: whole seconds,
  or an HTTP date in IMF-fixdate form (`Tue, 22 Dec 2026 10:01:00 GMT`); anything else is
  `undefined`. The result is clamped to `MAX_RETRY_AFTER_SECONDS` (one day), so it is always
  safe to pass to `setTimeout`. It is set on 429s and on `503 avatars_busy`.

### Types

```ts
import type { Activity, LoggedSubmission, MyProfile, Schemas, paths } from "@ecorise/api-client";

type Cheer = Schemas["ActivityTogether"]; // any component schema by name
```

Aliases are exported for the common schemas (`Activity`, `ActivityPage`, `LogRequest`,
`LoggedSubmission`, `TokenPair`, `MyProfile`, `UserSettings`, `Summary`, `LeaderboardEntry`,
`ActivityTogether`, `ErrorResponse`, ... see `src/types.ts`).
