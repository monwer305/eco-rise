# Configuration

All services load settings through `eco_common.config.SettingsManager`, wrapped by each
service's `app/config_utils.py` (`Settings` pydantic model + `ConfigMapper`).

## Load order (later wins)

1. **YAML file**: `CONFIG_FILE` env var, default `config.yml`. A relative path is resolved
   against the current directory first, so run services from their own directory.
2. **AWS SSM Parameter Store**: only if `CONFIG_SSM_PARAMETER_PATH` is set. Parameters under
   that path named after settings (e.g. `/eco-rise/auth-service/POSTGRES_PASSWORD`) override the
   YAML. Region from `CONFIG_SSM_REGION`, `AWS_REGION` or `AWS_DEFAULT_REGION`.
3. **Environment variables** named exactly like the setting (`DATABASE_URL`, `REDIS_URL`, ...).
   List-typed settings accept comma-separated values.

Only keys declared on the service's `Settings` model are read; unknown keys are ignored.

## Files per service

| File | Used by |
| --- | --- |
| `config.yml` | Local development (dev-only credentials, never real secrets) |
| `config.ci.yml` | CI migration smoke test against the CI Postgres |
| `tests/test_config.yml` | pytest (activity, leaderboard); auth builds its config inside `tests/conftest.py` |

## Adding a setting

1. Add the field to `Settings` in `app/config_utils.py` with a type and, if possible, a safe default.
2. Add it to `config.yml`, `config.ci.yml` and the test config.
3. Read it with `ConfigMapper.get().MY_SETTING`, never `os.environ`.
4. Document it in the service README if operators need to know about it.

## Key settings

| Service | Settings |
| --- | --- |
| auth-service | `POSTGRES_*`, `HEALTH_DB_TIMEOUT_SECONDS` (2 s: connect and query timeout of the `/health/ready` database check; one check at a time, cached 1 s), `JWT_PRIVATE_KEY_PATH`, `JWT_PUBLIC_KEY_PATH`, `JWT_KEY_ID`, `JWT_ISSUER`, `ACCESS_TOKEN_EXPIRES_MIN`, `REFRESH_TOKEN_EXPIRES_DAYS`, `REFRESH_REUSE_GRACE_SECONDS` (30: an exchanged refresh token presented later than this ends its session, ADR 0008; 0 = no grace), `PASSWORD_*`, `REDIS_URL` (shared rate limits; unset or down = counted per process), `RATE_LIMIT_*`, `SMTP_*` (`SMTP_TIMEOUT_SECONDS`: 10, connect and each command), `SUPER_ADMIN_*`, `INTERNAL_SECRET` (for `/internal/users/profiles`), `APP_URL` (links in emails), `EMAIL_VERIFICATION_EXPIRES_HOURS`, `REQUIRE_VERIFIED_EMAIL` (login needs a confirmed email; default off), `ACTIVITY_SERVICE_URL` + `LEADERBOARD_SERVICE_URL` (where a deleted account's data is deleted; unset = deletions wait in the outbox), `ACCOUNT_DELETION_*` (deletion outbox worker: on/off, poll interval (10 s), batch size, max retry delay (600 s), HTTP timeout), profile pictures ([ADR 0009](adr/0009-profile-pictures.md)): `AVATAR_BUCKET` + `AVATAR_PUBLIC_BASE_URL` (both set = on; e.g. `http://localhost:8333/ecorise-avatars`, the URL browsers load), `AVATAR_STORAGE_ENDPOINT_URL` (S3 API; unset = AWS S3), `AVATAR_STORAGE_REGION` (`us-east-1`), `AVATAR_STORAGE_ACCESS_KEY_ID` / `AVATAR_STORAGE_SECRET_ACCESS_KEY` (secrets: env or SSM only; unset = boto3's own chain), `AVATAR_STORAGE_TIMEOUT_SECONDS` (5), `AVATAR_MAX_BYTES` (2 MiB), `AVATAR_MAX_PIXELS` (16,777,216 = 4096x4096; JPEGs, decoded at 1/8 scale), `AVATAR_MAX_PIXELS_FULL_DECODE` (9,437,184 = 3072x3072: PNG and WebP, decoded at full size; ~40 MiB each), `AVATAR_MAX_CONCURRENT` (2 decoded at once per process, on a dedicated thread pool of that size) + `AVATAR_BUSY_TIMEOUT_SECONDS` (5; then 503 `avatars_busy`), `AVATAR_UPLOAD_RATE_LIMIT` (10) per `AVATAR_UPLOAD_RATE_WINDOW_SECONDS` (3600) per person (429) |
| activity-service | `DATABASE_URL`, `AUTH_SERVICE_URL`, `LEADERBOARD_SERVICE_URL`, `INTERNAL_SECRET` (must equal leaderboard's), `RATE_LIMIT_SUBMISSION_*`, `RATE_LIMIT_REDIS_URL`, `RABBITMQ_*`, `REQUEST_TIMEOUT_SECONDS`, `OUTBOX_*` (award outbox worker: poll interval, batch size, max retry delay, on/off) |
| community-service | `DATABASE_URL`, `REDIS_URL`, `AUTH_PUBLIC_KEY_PATH`, `INTERNAL_SECRET`, `CACHE_TTL_SECONDS`, `LEADERBOARD_PAGE_SIZE`, `RABBITMQ_*`, `AUTH_SERVICE_URL` + `PROFILE_LOOKUP_TIMEOUT_SECONDS` + `PROFILE_CACHE_SECONDS` (who on a board is public; unset = everyone anonymous), `COMMUNITY_MIN_PEOPLE` (default 3, at least 3: fewest different people behind a community amount, the goal's progress or a `/community/recent` group to show it; ADR 0016), `CIRCLES_ENABLED` (default off: every `/circles` route, the gateway's too, answers like an unknown one; the `/admin/circles` routes, the open-reports metric, export and account deletion work either way; needs `AUTH_SERVICE_URL`, whose names lookup also uses `PROFILE_LOOKUP_TIMEOUT_SECONDS`), `ACTIVITY_SERVICE_URL` (the activity is looked up when a circle's challenge is created, 2 s; unset or no answer = 503 `activities_unavailable`, everything else works) |
| api-gateway | `AUTH_SERVICE_URL`, `ACTIVITY_SERVICE_URL`, `LEADERBOARD_SERVICE_URL`, `REQUEST_TIMEOUT_SECONDS`, `MAX_CONNECTIONS_PER_SERVICE`, `UPSTREAM_KEEPALIVE_EXPIRY_SECONDS` (2 s: idle pooled connections closed, below uvicorn's 5 s keep-alive), `*_HEALTH_PATH`, `READINESS_TIMEOUT_SECONDS`, `CORS_ALLOW_ORIGINS` (exact origins `scheme://host[:port]`; credentials allowed, so `*` or a malformed entry stops startup), `TOGETHER_TIMEOUT_SECONDS` (counters added to a log response; default 1 s), `ACTIVITY_NAMES_TTL_SECONDS` (60 s), `ACTIVITY_NAMES_TIMEOUT_SECONDS` (2 s), `ACTIVITY_NAMES_MAX` (2000): activity titles in the community feed, cached from the catalogue; `COMMUNITY_GOAL_TTL_SECONDS` (30 s: the community goal, cached), `COMMUNITY_RECENT_TTL_SECONDS` (30 s: recent activity on Together, cached), `GOAL_CONTRIBUTION_TIMEOUT_SECONDS` (1 s: a log's `goal_contribution` without a cached goal); `REFRESH_COOKIE_NAME` (`ecorise_refresh`), `REFRESH_COOKIE_SECURE` (`true`; `false` only on local http), `REFRESH_COOKIE_DOMAIN` (none), `REFRESH_COOKIE_MAX_AGE_SECONDS` (7 days, fallback when the token's `exp` can't be read): web sessions, ADR 0008; `AVATAR_UPLOAD_MAX_BYTES` (2.25 MiB: largest picture upload body, 413 above) |

Every service also has the observability settings (`eco_common.observability.ObservabilitySettings`,
see [operations](operations.md)): `METRICS_PORT` (Prometheus metrics on their own port; unset = off),
`SENTRY_DSN` (error tracking; unset = off) and `SENTRY_TRACES_SAMPLE_RATE` (default 0).

Every service has `MAX_BODY_BYTES` too (default 1 MiB, like the ingress): a larger request body is
413 `body_too_large` (`eco_common.body_limit`). Profile picture uploads have their own limits instead:
the gateway's `AVATAR_UPLOAD_MAX_BYTES` and auth-service's `AVATAR_MAX_BYTES`.

Shared secret: `INTERNAL_SECRET` must be the same in activity-service, community-service and
auth-service, or HTTP awards get 401, every leaderboard entry shows as anonymous, and deleted
accounts' data is never deleted in the other services (alert `AccountDeletionsStuck`). Use a long random value outside local dev.

Not settings of a service, but read by the tooling:

| Variable | Used by | Default |
| --- | --- | --- |
| `TEST_DATABASE_URL` | the test suites (set by `make test`) | none; required for DB tests |
| `TEST_REDIS_URL` | `eco_common` Redis limiter tests | unset: those tests skip |
| `POSTGRES_PORT` | `make deps-up`, `make migrate`, `make test` | `5432` |
| `GATEWAY_PORT`, `RABBITMQ_UI_PORT`, `MAILHOG_UI_PORT` | `docker-compose.yml` | `8080`, `15672`, `8025` |
| `PROMETHEUS_PORT`, `ALERTMANAGER_PORT`, `GRAFANA_PORT` | `docker-compose.yml` (profile `monitoring`) | `9090`, `9093`, `3001` |
| `INTERNAL_SECRET`, `ACTIVITY_RABBITMQ_URL` | `docker-compose.yml` | `local-internal-secret`, the stack's RabbitMQ |
| `CIRCLES_ENABLED` | `docker-compose.yml`: community-service's setting of that name (`CIRCLES_ENABLED=true make stack-up` to try circles; Kubernetes sets it to `false`) | `false` |
| `SEAWEEDFS_S3_PORT` | `docker-compose.yml`: SeaweedFS's S3 port on the host (pictures are loaded from it) | `8333` |
| `AVATAR_STORAGE_ACCESS_KEY_ID` / `AVATAR_STORAGE_SECRET_ACCESS_KEY` | `docker-compose.yml`: auth-service's S3 key, which the `seaweedfs` container also turns into its bucket-only identity | dev-only values |
| `GATEWAY_TRUSTED_PROXIES` | `docker-compose.yml`: the gateway's `FORWARDED_ALLOW_IPS` | `127.0.0.1` |
| `GATEWAY_CORS_ALLOW_ORIGINS` | `docker-compose.yml`: the gateway's `CORS_ALLOW_ORIGINS` (comma-separated, exact origins `scheme://host[:port]`, no brackets, never `*`: anything else stops the gateway). Defaults to the web app in dev, `http://localhost:8081` (Expo web); set it empty to turn CORS off. The stack sets `REFRESH_COOKIE_SECURE=false` (plain http) | `http://localhost:8081` (the stack only; `config.yml` and Kubernetes: empty, CORS off) |
| `FORWARDED_ALLOW_IPS` | uvicorn in every service: whose `X-Forwarded-For` to trust | `127.0.0.1`; `*` for the backend services in the stack |

Logging is controlled by `LOG_LEVEL` and `LOG_FORMAT` (console or JSON) in every service.
