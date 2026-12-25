# eco_common — agent notes

Shared library used by every service through a Poetry path dependency. Read the root `CLAUDE.md` first.

- `config.py`: `SettingsManager` / `load_settings`. Loads YAML (`CONFIG_FILE`, default `config.yml`),
  then AWS SSM overrides (`CONFIG_SSM_PARAMETER_PATH`), then env vars. Env vars win.
- `logging.py`: `setup_logging()`, `get_logger()`, console/JSON formatters, redaction of sensitive keys.
  Every record gets `request_id` from `request_id.py`.
- `request_id.py`: `RequestIdMiddleware` (pure ASGI; `X-Request-ID` kept if valid, else new,
  echoed back; tags an unhandled error so `errors.py` logs and returns the id), `current_request_id()`,
  `request_id_headers()` for outbound calls.
- `db.py`: thread-safe sync/async engine and session pools keyed by database URL.
- `rate_limit.py`: in-memory and Redis sliding-window limiters.
- `enums.py`: `UserRole`, `AuditEventType`.
- `errors.py` / `pagination.py`: the one error body and the `Page[T]` list shape for every API.
- `body_limit.py`: `BodyLimitMiddleware` caps request bodies (413 `body_too_large`). Add it first in
  `create_app()`; a route that needs more gets its own limit in `route_limits`, by exact method and path.
- `nouns.py`: what an activity's logs are called when counted. `ActivityNoun` is for reading stored nouns and
  stays lenient; stricter rules go in `NewActivityNoun`, for writing.
- `contracts/events/`: event envelope and one Pydantic model per event and version (ADR 0010,
  `docs/events.md`); models only. After changing one run `make event-schemas` and commit
  `contracts/events/` (a test fails otherwise); a breaking change needs a new version.
- `personal_data.py`: `PERSONAL_DATA_SERVICES` (services holding a person's data: export path and
  key, whether auth's deletion worker asks them, order), `AUTH_LOCAL_STEPS` and the `PersonalDataTables`
  type with its actions (ADR 0012); data only. `testing.py` checks a service's `PERSONAL_DATA_TABLES`
  against its schema (`personal_data_problems`, `rows_linked_to`). A new service with personal data may only be added to
  `PERSONAL_DATA_SERVICES` once every auth-service replica runs the registry version (after
  ADR 0012's PR D drops the old `*_done_at` columns, always).
- `observability.py`: `ObservabilitySettings` (base of every service's `Settings`), Prometheus
  request metrics (`install_metrics`, on `METRICS_PORT`) and Sentry (`init_error_tracking`, only with `SENTRY_DSN`).

## Rules
- Only put code here when at least two services need it. No service-specific settings or models.
- Treat the public API as stable: services import these names directly. If you change a
  signature, update every caller in the same change.
- After any change, run the test suites of all four services, not just one.
- Keep dependencies minimal (pydantic, pyyaml, redis, prometheus-client, sentry-sdk). Optional
  extras (boto3, and sentry-sdk at runtime) must stay lazily imported.
