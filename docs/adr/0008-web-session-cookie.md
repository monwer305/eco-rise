# 0008. Keep the web refresh token in an httpOnly cookie set by the gateway

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
Phase 2 (`docs/roadmap.md`): "tokens per platform". Login returns a 15-minute access token and a
7-day refresh token (rotated on every use) in the JSON body. On mobile that is fine: the app
stores the refresh token in the Keychain / Keystore. In a browser, JavaScript would have to keep
it in `localStorage` or similar, where any XSS can read and exfiltrate a long-lived credential.
There was also no way to log out: a refresh token stayed usable until it expired.

An httpOnly cookie can't be read by JavaScript, but a cookie is sent automatically, so it
brings CSRF risk, and CORS with credentials is dangerous with a wildcard origin.

## Decision
- **Mobile and other non-browser clients: unchanged.** Tokens in the body; the refresh token in
  secure storage (documented for app developers in `services/api-gateway/README.md`).
- **Web: opt-in per request with `X-Session-Mode: cookie`** on `POST /v1/auth/login`,
  `/v1/auth/refresh` and `/v1/auth/logout`. The **gateway** does it (it is transport, not
  identity; auth-service keeps one body-based API for every client):
  - on a 200 from login/refresh it moves `refresh_token` from the body into
    `Set-Cookie: ecorise_refresh=...; HttpOnly; Secure; SameSite=Strict; Path=/v1/auth;
    Max-Age=<remaining lifetime>` (optional `Domain`); the body keeps `access_token` and
    `token_type`. Max-Age comes from the token's `exp`, base64-decoded **without** verifying
    (it only sizes the cookie; the token is never trusted by the gateway), with
    `REFRESH_COOKIE_MAX_AGE_SECONDS` as the fallback;
  - refresh/logout read the cookie when the body has no token (a body token wins), send
    `{"refresh_token": ...}` to auth-service and set the rotated cookie. A 401 does **not**
    clear the cookie: with two tabs refreshing the same cookie, the loser's 401 would delete the
    cookie the winner just rotated. Web clients make refresh single-flight across tabs (Web
    Locks / BroadcastChannel); only logout clears the cookie.
- **CSRF**, two checks, both needed before the cookie is read: the custom `X-Session-Mode`
  header (browsers can't send it cross-origin without a CORS preflight, which other origins
  fail), and an `Origin`, when present, that is in `CORS_ALLOW_ORIGINS` (else 403
  `csrf_rejected`). `SameSite=Strict` is a third layer. No other route reads cookies.
- **CORS** allows credentials whenever origins are configured. Every entry must be an exact
  origin (`scheme://host[:port]`, lowercase, no path): `"*"` or anything else stops startup.
  `X-Session-Mode` is an allowed header. A same-origin web app lists its own origin (browsers
  send `Origin` on same-origin POSTs).
- **Proxies that change the path prefix rewrite the cookie path.** The nginx front door serves
  the gateway under `/api`, so it has `proxy_cookie_path /v1/auth /api/v1/auth`. (A
  `REFRESH_COOKIE_PATH` setting was the alternative; the rewrite keeps the gateway unaware of
  how it is mounted and nginx working out of the box.)
- **Logout**: auth-service `POST /auth/logout {refresh_token}` revokes that token (204 for any
  token, revealing nothing about it) and `POST /auth/logout-all` (bearer access token) revokes
  all of the person's refresh tokens. The gateway's `/v1/auth/logout` always clears the cookie.
  Access tokens are not revoked (no denylist): they expire within `ACCESS_TOKEN_EXPIRES_MIN`.

## Consequences
- An XSS on the web app can still act as the user while the page is open (it can call refresh
  through the browser), but can no longer steal a 7-day credential.
- `SameSite=Strict` requires the web app and the gateway on the same site (e.g.
  `app.example.org` and `api.example.org`; `localhost:8081` and `localhost:8080` in dev). A web
  app on another site would need `SameSite=None` and a new decision.
- `Secure` cookies are never sent over plain http, so the local Docker stack sets
  `REFRESH_COOKIE_SECURE=false`; every deployed environment must use https.
- Logging out leaves the access token valid for up to 15 minutes; clients must drop it. If
  immediate revocation is ever needed, it takes an access-token denylist checked by every
  service (leaderboard-service verifies locally), which is a new decision.
- Changing the cookie name or path logs every web user out once (the old cookie is no longer read).

## Addition, 2026-12-26: refresh-token families
- Each login starts a **family** (`refresh_tokens.family_id`) and a rotation stays in it. Of several
  simultaneous refreshes with one token, exactly one succeeds. Logout ends the whole family, so a
  refresh racing it leaves nothing behind.
- **Reuse**: a token presented again after it was exchanged means that someone kept a copy. We can't
  tell the thief from the owner, so auth-service ends the family, writes the audit event
  `auth.refresh.reuse` and gives the usual generic 401. Other logins of the account go on.
- **Grace** (`REFRESH_REUSE_GRACE_SECONDS`, 30; 0 turns it off): within it, the old token gets only
  the 401. The app's requests time out after 15 s and may be retried, and tabs without Web Locks can
  refresh the same cookie at once: the loser's 401 must not end the session the winner just
  renewed. It never gets a new token. The cost: a thief who replays a token within 30 s of its rotation
  isn't noticed (and gets nothing).
- **What it can't see**: if a thief rotates the token first and the owner's own client presents the old
  one within the grace, the owner just gets a 401 and signs in again, and nobody is told. The same
  if the owner comes back only after their old token expired. A family has no maximum age, so
  that thief stays signed in until a logout-all or a password change.
- Every path that issues, rotates or revokes refresh tokens locks the person's row first, then the tokens.
  A lock on the token alone would let a password change miss the token a refresh is inserting.
