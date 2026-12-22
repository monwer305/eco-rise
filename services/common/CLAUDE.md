# eco_common — agent notes

Shared library used by every service through a Poetry path dependency. Read the root `CLAUDE.md` first.

- `config.py`: `SettingsManager` / `load_settings`. Loads YAML (`CONFIG_FILE`, default `config.yml`),
  then AWS SSM overrides (`CONFIG_SSM_PARAMETER_PATH`), then env vars. Env vars win.
- `logging.py`: `setup_logging()`, `get_logger()`, console/JSON formatters, redaction of sensitive keys.
- `db.py`: thread-safe sync/async engine and session pools keyed by database URL.
- `rate_limit.py`: in-memory and Redis sliding-window limiters.
- `enums.py`: `UserRole`, `AuditEventType`.

## Rules
- Only put code here when at least two services need it. No service-specific settings or models.
- Treat the public API as stable: services import these names directly. If you change a
  signature, update every caller in the same change.
- After any change, run the test suites of all four services, not just one.
- Keep dependencies minimal (pydantic, pyyaml, redis). Optional extras (boto3) must stay lazily imported.
