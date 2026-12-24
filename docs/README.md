# EcoRise documentation

| Doc | What it covers |
| --- | --- |
| [product.md](product.md) | What EcoRise is for, its principles, how success is measured |
| [operations.md](operations.md) | Metrics, alerts and what to do for each, error tracking |
| [roadmap.md](roadmap.md) | The phased plan: groundwork, shared impact, apps, belonging, organisations, AI |
| [agent-workflow.md](agent-workflow.md) | How the agent team (manager, coder, reviewer, security, qa, ...) works together, and its ground rules |
| [frontend-guidelines.md](frontend-guidelines.md) | Rules for the web and mobile apps: stack, API use, privacy, visual identity, required UI states, accessibility, testing |
| [architecture.md](architecture.md) | Services, endpoints, data, integration points, security posture |
| [development.md](development.md) | Local setup, running services, ports, dev dependencies |
| [events.md](events.md) | Event catalogue: the envelope, every event, its producer, consumers and personal data |
| [configuration.md](configuration.md) | How config is loaded, precedence, per-service settings |
| [testing.md](testing.md) | Test layout, fixtures, how to run, what CI checks |
| [conventions.md](conventions.md) | Code layout, style, logging, migrations, API rules |
| [known-issues.md](known-issues.md) | Bugs and tech debt that are known but not fixed yet |
| [adr/](adr/) | Architecture Decision Records |

Service-level docs live next to the code:

- `services/auth-service/README.md`, `ENDPOINTS.md`
- `services/activity-service/README.md`, `ENDPOINTS.md`
- `services/leaderboard-service/README.md`, `DESIGN.md`
- `services/api-gateway/README.md`
- `services/nginx/README.md`

AI agents: start with [`/CLAUDE.md`](../CLAUDE.md).
