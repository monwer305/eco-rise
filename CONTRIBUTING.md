# Contributing to EcoRise

1. Branch from `develop`: `feature/<topic>`, `fix/<topic>` or `chore/<topic>`.
2. Set up locally: [docs/development.md](docs/development.md).
3. Follow [docs/conventions.md](docs/conventions.md). AI agents also follow [CLAUDE.md](CLAUDE.md).
4. Before pushing: `make lint SERVICE=<name>` and `make test SERVICE=<name>` (all services if you touched `services/common`).
5. Open a PR into `develop` and fill in the template.

Optional: `pre-commit install` runs ruff, black and basic hygiene checks on every commit.

Never commit secrets, `.env` files or private keys.
