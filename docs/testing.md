# Testing

## Running

```bash
make test SERVICE=auth-service          # one service
make test-all                           # every service + eco_common
cd services/auth-service && poetry run pytest tests/test_auth_endpoints.py -k login -x   # targeted
poetry run pytest --cov=app --cov-report=term                                              # coverage
```

## How the suites are isolated

Tests never need Postgres, Redis, RabbitMQ or another running service.

| Service | Database | Config | External calls |
| --- | --- | --- | --- |
| auth-service | SQLite in a pytest tmp dir | built in `tests/conftest.py` (also writes a test RSA key pair) | none |
| activity-service | `sqlite+aiosqlite` | `tests/test_config.yml` forced via `CONFIG_FILE` | users injected via `make_admin_user` / `make_regular_user` fixtures; rate limiter replaced |
| leaderboard-service | `sqlite+aiosqlite` | `tests/test_config.yml`, `INTERNAL_SECRET` set in `conftest.py` | auth bypassed with `app.dependency_overrides[get_token_payload]` |
| api-gateway | none | the service's `config.yml` (via `CONFIG_FILE` default) | downstream services mocked with `respx` |

## Writing tests

- Put tests in the service's `tests/`, named `test_<area>.py`.
- Reuse the fixtures in `conftest.py`. Don't open real network connections.
- Cover the failure paths too: 401/403 for auth, 422 for validation, downstream outages.
- A bug fix starts with a test that reproduces it.

## CI

`.github/workflows/develop-ci.yml` (push/PR to `develop`): for each service, `ruff check app`,
`pylint app --errors-only`, and `pytest --cov`.

`.github/workflows/ci.yml` (push to `main`, all PRs): pytest per service, then an Alembic
`upgrade head` smoke test for auth, activity and leaderboard against Postgres 15 using `config.ci.yml`.
