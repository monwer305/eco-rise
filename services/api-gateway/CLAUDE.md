# api-gateway — agent notes

Thin public façade over auth, activity and leaderboard. Read the root `CLAUDE.md` first.

- Entry point: `app/main.py`; health at `GET /health`.
- Routes: `app/api/routes/auth.py` (login/register/refresh pass-through),
  `activities.py` (catalogue + log), `gateway.py` (`GET /me/summary` aggregation).
- Downstream clients: `app/services/{auth,activity,leaderboard}.py` on top of `http_client.py`.
  Base URLs come from `AUTH_SERVICE_URL`, `ACTIVITY_SERVICE_URL`, `LEADERBOARD_SERVICE_URL`.

## Rules specific to this service
- No business logic and no database here: the gateway forwards, aggregates and maps errors.
  If a feature needs state, it belongs in a backend service.
- Forward the caller's `Authorization` header unchanged; don't re-sign or decode-and-trust tokens.
- Map downstream failures to clear gateway errors (timeouts → 504, unreachable → 503) without leaking
  internal URLs or stack traces.
- `app/keys/` is not referenced by any code; don't build on it (see `docs/known-issues.md`).
- Tests mock downstream services with `respx`; never call real services. Run `poetry run pytest`.
