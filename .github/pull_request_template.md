## What and why

<!-- One or two sentences. Link the issue if there is one. -->

## Services touched

- [ ] auth-service
- [ ] activity-service
- [ ] leaderboard-service
- [ ] api-gateway
- [ ] common (eco_common), so all services' tests were run
- [ ] docs / infra / CI only

## Checklist

- [ ] Tests added or updated, and `make test SERVICE=...` passes
- [ ] `make lint SERVICE=...` passes
- [ ] Flyway migration (`db/migrations/V<n>__*.sql`) included for model changes; drift test passes
- [ ] New settings added to `config.yml`, `config.ci.yml` and the test config
- [ ] Service README / ENDPOINTS updated for API changes
- [ ] Cross-service contract change? ADR added in `docs/adr/`
- [ ] No secrets, keys or `.env` files committed
