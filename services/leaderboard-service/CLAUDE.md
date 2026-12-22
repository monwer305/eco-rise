# leaderboard-service — agent notes

Point aggregation and rankings. Read the root `CLAUDE.md` first. Design rationale: `DESIGN.md`.

- Entry point: `app/main.py`; routers are assembled in `app/api/__init__.py`:
  `/health`, `/leaderboard/*` (public + `/me`), `/internal/*` (service-to-service), `/admin/*`.
- Token verification is local: `app/core/security.py` checks RS256 tokens against
  `AUTH_PUBLIC_KEY_PATH` (`keys/public.pem`, a copy of auth-service's public key).
- Score logic: `app/services/leaderboard.py`. Redis cache: `app/cache.py` (optional, `REDIS_URL`).
- RabbitMQ consumer for `activity.completed`: `app/workers/rabbitmq.py`, started at app startup
  when `RABBITMQ_URL` is set.
- Async SQLAlchemy; models in `app/models.py`, schemas in `app/schemas.py`.

## Rules specific to this service
- `/internal/leaderboard/update` must keep checking `X-Internal-Secret` against `INTERNAL_SECRET`.
- Score updates must be safe to replay. If you touch the consumer, think about duplicate
  messages and say how your change handles them.
- Redis is a cache only: every read path must work with `REDIS_URL` unset.
- Tests use `tests/test_config.yml`, `tests/test_public.pem` and set `INTERNAL_SECRET` in
  `tests/conftest.py`. Run `poetry run pytest` from this directory.
