# Local development

## Prerequisites

- Python **3.13** (`pyenv install 3.13` works well)
- Poetry **2.x** (`pipx install poetry`; CI pins 2.4.3, and the lock files need 2.x)
- Docker (for Postgres, Redis, RabbitMQ, MailHog)
- Optional: `make`, `pre-commit`, VS Code REST Client (for the `.http` files)
- For the TypeScript workspace (`packages/`, later `apps/`): Node **22** (`.nvmrc`) and pnpm
  (version pinned in the root `package.json`; see "Node and pnpm" below)

## First-time setup

```bash
make install-all                 # poetry install --with dev in every service
make keys                        # dev JWT key pair (never committed)
make deps-up                     # Postgres :5432, Redis :6379, RabbitMQ :5672 (UI :15672), MailHog :1025 (UI :8025), all on 127.0.0.1
make migrate-all                 # Flyway: bring the three dev databases to the latest version
pre-commit install               # optional, runs ruff/black/hygiene checks on commit
```

The Postgres container creates one database and one login per service on its first start
(`infra/local/postgres-init.sql`), plus a `*_test` database for each that `make test` rebuilds:

| Service | Dev database | Test database | User / password (dev only) |
| --- | --- | --- | --- |
| auth-service | `auth_service_db` | `auth_service_test` | `auth_user1` / `Auth123` |
| activity-service | `activity_service_db` | `activity_service_test` | `activity_user` / `activity_pass` |
| community-service | `leaderboard` | `leaderboard_test` | `leaderboard_user` / `leaderboard_pass` |

If a port is already taken on your machine, override it: `POSTGRES_PORT=55432 make deps-up`
(and pass the same variable to `make migrate`/`make test`). `make deps-reset` deletes the data
and re-runs the init script on the next `deps-up`.

Then bootstrap the super admin:

```bash
cd services/auth-service && CONFIG_FILE=config.yml poetry run python -c "from app.bootstrap import bootstrap; bootstrap()"
```

## Database migrations (Flyway)

Each service has a Flyway project in `services/<svc>/db/`:

```
db/
  flyway.toml        settings: where migrations are, naming rules, and one environment per database
  migrations/
    V1__baseline.sql
    V2__...sql       numbered SQL files, run in order, each recorded in flyway_schema_history
```

`flyway.toml` defines two environments: **`dev`** (the default: the service's development
database, also used by the Docker stack) and **`test`** (the `*_test` database, the only one
where `clean` is allowed). The database host comes from `FLYWAY_DB_HOST`, because it differs
by where Flyway runs: `postgres` inside Docker Compose, `localhost` in CI. For any other
database, override with `FLYWAY_URL`, `FLYWAY_USER`, `FLYWAY_PASSWORD`, which take precedence
over the file.

Flyway runs from its Docker image, so there is nothing to install. The Makefile, the stack and CI
all mount `db/` at `/flyway/project` and run Flyway there, so they share this one config:

```bash
make migrate SERVICE=community-service   # apply pending migrations to the dev database
make migrate-info SERVICE=community-service   # what's applied, what's pending
make test-db SERVICE=community-service   # clean + migrate the test database
```

To change the schema: add `V<next>__<what_changed>.sql`, update the SQLAlchemy model to match,
and run `make test`; the drift test fails if the two disagree. Never edit a migration that has
been merged. See `.claude/commands/new-migration.md` and
[ADR 0003](adr/0003-adopt-flyway.md).

**Moving an existing database off Alembic.** `V1__baseline.sql` reproduces the last Alembic
schema exactly, so an existing database is adopted instead of rebuilt:

```bash
# once per database, from the repo root; FLYWAY_URL/USER/PASSWORD point at that database
docker run --rm --network host -v "$PWD/services/auth-service/db:/flyway/project:ro" -w /flyway/project \
  -e FLYWAY_DB_HOST=unused -e FLYWAY_URL=jdbc:postgresql://<host>:5432/auth_service_db \
  -e FLYWAY_USER=... -e FLYWAY_PASSWORD=... \
  flyway/flyway:11 -baselineVersion=1 baseline
# then the same command with `migrate` instead of `-baselineVersion=1 baseline`:
# applies V2 onwards (V4 drops alembic_version)
```

### JWT keys

auth-service signs tokens with `services/auth-service/keys/private.pem`; community-service
verifies them with a copy of the public key at `services/community-service/keys/public.pem`.
`make keys` generates a fresh pair and copies the public key (it refuses to overwrite existing keys).

## After the rename to community-service

leaderboard-service is now community-service ([ADR 0013](adr/0013-circles-and-shared-challenges.md)).
Its database, queue, metrics, API paths, port and `LEADERBOARD_SERVICE_URL` keep their names. With a
checkout or stack from before the rename:

1. `git pull`
2. `make stack-up`. Before starting, it copies auth-service's public key to
   `services/community-service/keys/` if it's missing, and removes the old `leaderboard-service`
   container, which would otherwise keep taking events from the same queue. Data is untouched.
3. `make install SERVICE=community-service`: Poetry's virtualenv depends on the folder's path. Make
   targets now take `SERVICE=community-service`.
4. If monitoring runs: `make monitoring-up`, then `docker compose --profile monitoring restart prometheus`.
   The first alone isn't enough: Compose doesn't recreate a container when only a mounted file changed.
5. Once the stack works, delete the leftover `services/leaderboard-service/` by hand. It holds only
   ignored files (the old key copy, caches); check for a `.env` of your own first.

- **Without `make stack-up`** (`docker compose up`, or `make run` on the host): first run
  `infra/local/community-rename.sh keys container` (`keys` alone if you have no Docker stack). If
  Docker already created `services/community-service/keys` as root, `sudo chown "$USER"` it first.
- **Minikube:** `make k8s-up`; its deploy step deletes the old Deployment and Service.
- **Back on a branch from before the rename**, community-service is the leftover container. Remove it
  before that branch's `make stack-up`. That branch needs `services/leaderboard-service/keys/public.pem`:
  if you deleted the folder, copy auth-service's `public.pem` there again.

  ```bash
  docker rm -f $(docker ps -aq --filter label=com.docker.compose.project=eco-rise \
    --filter label=com.docker.compose.service=community-service)
  ```

## Running

```bash
make run SERVICE=auth-service         # :8000
make run SERVICE=activity-service     # :8004
make run SERVICE=community-service    # :8005
make run SERVICE=api-gateway          # :8080
```

Interactive API docs are at `http://localhost:<port>/docs`.
`services/test.http` walks through a full user journey across services; each service also has its own `test.http`.

## Fake data for the local stack (dev seed)

An empty stack makes the app look broken ("you and 0 others"). With the stack up (`make stack-up`):

```bash
make seed                              # FAKE DATA: 14 activities, 40 fake people logging and cheering today
make seed ARGS=--purge-test-data       # first retire activities left by e2e/QA/black-box runs
make seed-clean                        # delete the fake people, retire the seed's activities
make seed-clean ARGS=--purge-test-data # and retire the test leftovers too
```

`tests/blackbox/dev_seed.py` uses only the gateway's public API (as the admin from the dev config
and as each fake person), never the database, and refuses any base URL but localhost/127.0.0.1.
Re-running is safe: activities are matched by the ids kept in `tests/blackbox/.dev-seed.json`
(gitignored, so a retired one comes back; a same-title activity the seed didn't create is left
alone with a warning), people are `seed.1@example.com` to `seed.40@example.com`
(passwords derived from the dev admin password), and every log has a stable Idempotency-Key, so a
second run the same day adds nothing; a run on another day logs that day. A few people are public
with made-up names, the rest anonymous.

- Logs are all today: the API can't back-date them, so week/month views fill up only over days.
- The impact figures are estimates, not authoritative (sources in the script's header).
- `seed-clean` doesn't lower the shared totals: account deletion keeps a person's logs in the
  counters, unlinked (ADR 0007). Re-seeding after a clean adds on top.
- Test leftovers are activities whose titles start with `E2E `, `QA`, `BBT `,
  `Supercalifragilistic` or `Unroutable check`; they're deactivated, not deleted.

## Node and pnpm (apps and packages)

The apps and their shared packages (`apps/client`, the Expo app for iOS, Android and web;
`packages/api-client`, the typed gateway client; `packages/ui`, design tokens and components)
are a pnpm workspace at the repo root, separate from the Python services. How to run the app:
[`apps/client/README.md`](../apps/client/README.md). Node 22 (`.nvmrc`, `.node-version`); pnpm through Corepack, at the
exact version in `package.json`'s `packageManager`.

```bash
corepack enable                  # once; provides the pinned pnpm
pnpm install --frozen-lockfile   # installs every workspace package (pnpm-lock.yaml is committed)
pnpm typecheck && pnpm lint && pnpm test && pnpm build   # each runs in every package
pnpm check-generated             # the API client matches services/api-gateway/openapi.json
pnpm --filter @ecorise/api-client generate   # after `make openapi`: regenerate, then commit both
make app-check                   # the apps: typecheck, lint, unit tests (in Docker without Node)
make app-web                     # the app on web with live reload, http://localhost:8081 (slow on /mnt/c)
make app-preview                 # same port, built export in nginx: fast, no live code changes; make app-preview-down stops it
                                 # (a rebuild serves the old version until the new one is ready)
```

Without Node on the host, run the same commands in the Node image (as your user, so files
aren't root-owned):

```bash
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp/home -v "$PWD":/repo -w /repo \
  node:22-bookworm-slim bash -c 'mkdir -p /tmp/home/bin && corepack enable --install-directory /tmp/home/bin && \
  PATH=/tmp/home/bin:$PATH pnpm install --frozen-lockfile && PATH=/tmp/home/bin:$PATH pnpm test'
```

## Releasing

Nothing is released automatically, and nothing here has been released yet: it needs the owner's
accounts (below). Release from `develop` or `main`, always a commit the gate accepts.

**Automated**

- CI's `app` job builds a release web export on every change to the app (https gateway, no local
  URL in the bundle), so a release build can't break unnoticed.
- GitHub Actions > **Release** > Run workflow (`.github/workflows/release.yml`, by hand only):
  - *The gate* (`.github/scripts/release_gate.py`) refuses unless CI's run for the **push** of
    exactly this commit succeeded and its black-box job really ran and succeeded. PR runs don't
    count: they skip suites their files don't touch. Refused because CI is still running or
    failed: wait or fix it, then start the workflow again.
  - *The web build*, kept as the artifact `ecorise-web-<commit>` for 7 days. It deploys nothing.

**What the owner needs**

| For | Account or setting |
| --- | --- |
| Web | A domain with https for the gateway and the app, and a static host. The repository variable `EXPO_PUBLIC_API_URL` (the gateway's https URL without `/v1`; public, not a secret) |
| Any mobile build | An [Expo](https://expo.dev) account |
| iOS (also internal builds) | The paid Apple Developer Program |
| Google Play | A Google Play Developer account, the app created in Play Console, and a Google service account key uploaded to Expo |

**Web:** set the variable, run the workflow, download the artifact and put it on the host. Unknown
paths must serve `index.html`; send the headers in `frontend-guidelines.md` section 8; add the
app's origin to the gateway's `GATEWAY_CORS_ALLOW_ORIGINS`, and keep app and gateway on the same
site for the session cookie ([ADR 0008](adr/0008-web-session-cookie.md)).

**Mobile**, from `apps/client` (`npm install --global eas-cli`), after the Release workflow's gate
passed for the checked-out commit; EAS itself doesn't check the gate:

```bash
eas login
eas init                    # once: writes the project id into app.json; commit it
# once per environment (preview, production); not a secret, it ends up in the app
eas env:set --name EXPO_PUBLIC_API_URL --value https://<gateway> --environment preview --visibility plaintext
eas device:create           # iOS internal builds only: register each test device
eas build --platform all --profile preview      # to try: an apk, and iOS for registered devices
eas build --platform all --profile production   # for the stores
eas submit --platform ios --profile production      # TestFlight
eas submit --platform android --profile production  # Play's internal testing track
```

The first build of each platform asks to create the signing credentials; let EAS keep them. Never
commit keys, certificates or `credentials.json`.

`apps/client/eas.json`:

- `appVersionSource: remote`: EAS counts the build numbers, and `production` increments them.
  Stores refuse a repeated number, and counting in the repo would need a commit per build. The
  version people see is still `version` in `app.json`: raise it by hand for each release.
- `node` is an exact version because EAS accepts no other; CI checks its major against `.nvmrc`.
  `corepack` provides the pnpm in `package.json`. `requireCommit` refuses uncommitted changes.
- Without `EXPO_PUBLIC_API_URL` in the EAS environment the build fails (`api-url.js`).
- There's no `development` profile: it needs `expo-dev-client`, which isn't installed.

## Docker Compose

- `docker-compose.deps.yml` (project `eco-rise-deps`): infrastructure for running services on
  the host: Postgres, Redis, RabbitMQ, MailHog, and a `flyway` tool container. `make deps-up`.
- `docker-compose.yml` (project `eco-rise`): the whole system. `make stack-up` builds one image
  per service from `services/Dockerfile`, runs Flyway on each database, bootstraps the super
  admin (`SUPER_ADMIN_*` in `services/auth-service/config.yml`) and starts everything. Only the
  gateway (:8080, every interface), RabbitMQ UI (:15672), MailHog UI (:8025) and the picture
  proxy (:8333) are published, the last three on 127.0.0.1 only; override with `GATEWAY_PORT`,
  `RABBITMQ_UI_PORT`, `MAILHOG_UI_PORT`, `SEAWEEDFS_S3_PORT`. `make stack-down ARGS=-v` wipes it.
  The gateway is reachable from your LAN with the dev super admin's default password: set
  `GATEWAY_PORT=127.0.0.1:8080` unless you test on a phone.
  Set `ACTIVITY_RABBITMQ_URL=` (empty) to exercise the HTTP award path instead of RabbitMQ.

The two projects use separate volumes, so the stack and the host-run setup don't share data.
