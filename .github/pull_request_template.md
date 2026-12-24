<!-- Review guide first: the owner reads every PR. Keep a PR under about 400 changed lines,
generated files excluded (docs/agent-workflow.md, PR size budget). -->

## What and why

<!-- One plain paragraph: what changed and why. Link the issue if there is one. -->

## Where to look

<!-- The 2-3 riskiest spots, as file:line with a reason each. Always list these when touched:
auth and tokens, migrations, personal data, deletion and export, CI and deploy config,
new dependencies. -->

- `path/to/file.py:123`: why it's risky

## What breaks if it's wrong

<!-- The user-visible or operational failure if a mistake slipped through. -->

## Generated / skip

<!-- e.g. services/api-gateway/openapi.json, packages/api-client/src/schema.ts, lock files. -->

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
