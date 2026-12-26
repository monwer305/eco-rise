# EcoRise developer commands.
# Most targets act on one service: `make test SERVICE=auth-service`.
# `*-all` targets loop over every Python service.

SERVICES  := auth-service activity-service community-service api-gateway
SERVICE   ?=
SVC_DIR    = services/$(SERVICE)
CONFIG    ?= config.yml

# Local port convention (matches config.yml files and services/test.http)
PORT_auth-service        := 8000
PORT_activity-service    := 8004
PORT_community-service   := 8005
PORT_api-gateway         := 8080

# Test database per service, for TEST_DATABASE_URL: <test db> <user> <password>. Dev-only
# values; Flyway's own settings live in services/<svc>/db/flyway.toml.
DB_auth-service        := auth_service_test     auth_user1       Auth123
DB_activity-service    := activity_service_test activity_user    activity_pass
DB_community-service   := leaderboard_test      leaderboard_user leaderboard_pass
DB_SERVICES            := auth-service activity-service community-service

POSTGRES_PORT ?= 5432
DEPS_COMPOSE   = docker compose -f docker-compose.deps.yml
db_field       = $(word $(1),$(DB_$(SERVICE)))
# $(call flyway,<flyway args...>): run Flyway with SERVICE's db/flyway.toml against the compose Postgres.
# Starts Postgres if missing but never recreates it (worktrees share gp_postgres; a recreate kills
# other runs' connections), then runs Flyway with --no-deps. `make deps-up` applies config changes.
flyway         = { $(DEPS_COMPOSE) up -d --no-recreate --wait postgres >/dev/null 2>&1 || \
                   { echo "ERROR: could not start/reach deps Postgres (try make deps-up)"; false; }; } && \
                 $(DEPS_COMPOSE) run --rm --no-deps -T -v "$(CURDIR)/$(SVC_DIR)/db:/flyway/project:ro" flyway $(1)
TEST_DATABASE_URL = postgresql+psycopg://$(call db_field,2):$(call db_field,3)@localhost:$(POSTGRES_PORT)/$(call db_field,1)

.DEFAULT_GOAL := help
.PHONY: monitoring-up monitoring-check help require-service require-db-service install install-all test test-all lint lint-all \
        format migrate migrate-all migrate-info test-db run deps-up deps-down deps-reset \
        stack-up stack-down stack-logs keys blackbox blackbox-test seed seed-clean openapi event-schemas api-client api-client-check \
        app-check app-build app-web app-preview app-preview-down app-e2e app-icons \
        k8s-start k8s-images k8s-secrets k8s-deploy k8s-up k8s-status k8s-port-forward k8s-blackbox k8s-delete k8s-stop

help: ## Show this help
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | \
	  awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'
	@echo ""
	@echo "  Services: $(SERVICES)"
	@echo "  Example:  make test SERVICE=activity-service"

require-service:
	@if [ -z "$(SERVICE)" ]; then echo "SERVICE is required, e.g. SERVICE=auth-service"; exit 1; fi
	@if [ ! -d "$(SVC_DIR)" ]; then echo "Unknown service: $(SERVICE)"; exit 1; fi

require-db-service: require-service
	@if [ -z "$(DB_$(SERVICE))" ]; then echo "$(SERVICE) has no database"; exit 1; fi

install: require-service ## Install deps (incl. dev) for SERVICE
	cd $(SVC_DIR) && poetry install --no-interaction --with dev

install-all: ## Install deps for every service
	@for s in $(SERVICES); do echo "==> $$s"; (cd services/$$s && poetry install --no-interaction --with dev) || exit 1; done

test: require-service ## Run pytest for SERVICE (DB services: on a fresh Flyway-migrated Postgres test DB)
ifneq ($(DB_$(SERVICE)),)
	@$(MAKE) --no-print-directory test-db SERVICE=$(SERVICE)
	cd $(SVC_DIR) && TEST_DATABASE_URL=$(TEST_DATABASE_URL) poetry run pytest $(ARGS)
else
	cd $(SVC_DIR) && poetry run pytest $(ARGS)
endif

test-all: ## Run pytest for every service and eco_common
	@for s in $(SERVICES) common; do echo "==> $$s"; $(MAKE) --no-print-directory test SERVICE=$$s ARGS=-q || exit 1; done

test-db: require-db-service ## Recreate SERVICE's test database from the Flyway migrations
	@out=$$($(call flyway,-environment=test clean migrate) 2>&1); rc=$$?; \
	  echo "$$out" | grep -E "Successfully applied|up to date|ERROR" ; exit $$rc

lint: require-service ## Run ruff + pylint (errors only) for SERVICE, as CI does
	cd $(SVC_DIR) && poetry run ruff check app && poetry run pylint app --errors-only

lint-all: ## Lint every service
	@for s in $(SERVICES); do echo "==> $$s"; $(MAKE) --no-print-directory lint SERVICE=$$s || exit 1; done

format: require-service ## Format SERVICE with black + ruff --fix
	cd $(SVC_DIR) && poetry run black app tests && poetry run ruff check --fix app tests

migrate: require-db-service ## Apply Flyway migrations to SERVICE's dev database
	$(call flyway,migrate)

migrate-all: ## Apply Flyway migrations to every service's dev database
	@for s in $(DB_SERVICES); do echo "==> $$s"; $(MAKE) --no-print-directory migrate SERVICE=$$s || exit 1; done

migrate-info: require-db-service ## Show Flyway migration status for SERVICE's dev database
	$(call flyway,info)

run: require-service ## Run SERVICE with uvicorn --reload on its conventional port
	cd $(SVC_DIR) && CONFIG_FILE=$(CONFIG) poetry run uvicorn app.main:app --reload --port $(PORT_$(SERVICE))

deps-up: ## Start Postgres, Redis, RabbitMQ and MailHog for local dev
	$(DEPS_COMPOSE) up -d --wait

deps-down: ## Stop local dev dependencies (data is kept)
	$(DEPS_COMPOSE) down

deps-reset: ## Stop local dev dependencies AND delete their data (re-creates databases on next up)
	$(DEPS_COMPOSE) down -v

stack-up: ## Build and run the full stack in Docker (gateway on :8080). Needs `make keys` first
	@test -f services/auth-service/keys/private.pem || (echo "No JWT keys: run 'make keys' first" && exit 1)
	@infra/local/community-rename.sh keys
	docker compose build  # before the old container goes: a failed build changes nothing
	@infra/local/community-rename.sh container
	docker compose up -d --wait

stack-down: ## Stop the full Docker stack and its monitoring (add ARGS=-v to delete its data)
	@infra/local/community-rename.sh container
	docker compose --profile monitoring down $(ARGS)

monitoring-up: ## Add Prometheus (:9090), Alertmanager (:9093) and Grafana (:3001) to the running stack
	docker compose --profile monitoring up -d prometheus alertmanager grafana

monitoring-check: ## Validate the Prometheus config and unit-test the alert rules (promtool)
	docker run --rm --entrypoint promtool -v "$(CURDIR)/monitoring/prometheus:/etc/prometheus:ro" -w /etc/prometheus $(PROMETHEUS_IMAGE) check config prometheus.yml
	docker run --rm --entrypoint promtool -v "$(CURDIR)/monitoring/prometheus:/etc/prometheus:ro" -w /etc/prometheus $(PROMETHEUS_IMAGE) test rules alerts.test.yml
	docker run --rm --entrypoint amtool -v "$(CURDIR)/monitoring/alertmanager:/etc/alertmanager:ro" $(ALERTMANAGER_IMAGE) check-config /etc/alertmanager/alertmanager.yml

stack-logs: ## Follow logs of the full Docker stack
	docker compose logs -f --tail=100

PROMETHEUS_IMAGE   ?= prom/prometheus:v3.1.0
ALERTMANAGER_IMAGE ?= prom/alertmanager:v0.28.0

openapi: ## Regenerate the gateway's OpenAPI contract (services/api-gateway/openapi.json)
	cd services/api-gateway && poetry run python scripts/openapi.py
	@echo "Next: 'make api-client' regenerates packages/api-client from it; commit both."

event-schemas: ## Regenerate contracts/events/ (JSON Schema + examples) from eco_common's event models
	cd services/common && poetry run python -m eco_common.contracts.export

# TypeScript workspace (packages/api-client). Uses pnpm on PATH (`corepack enable`); without it,
# runs the same commands in the pinned Node image as your uid (docs/development.md).
# NODE_DOCKER_ARGS adds `docker run` options (e.g. --name).
NODE_IMAGE       ?= node:22-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e
NODE_DOCKER_ARGS ?=
HAVE_PNPM        := $(shell command -v pnpm 2>/dev/null)
# $(call pnpm_run,<commands using pnpm>)
ifneq ($(HAVE_PNPM),)
pnpm_run = sh -ec '$(1)'
else
pnpm_run = docker run --rm $(NODE_DOCKER_ARGS) --user "$$(id -u):$$(id -g)" -e HOME=/tmp/home \
  -e COREPACK_ENABLE_DOWNLOAD_PROMPT=0 -v "$(CURDIR)":/repo -w /repo $(NODE_IMAGE) \
  bash -ec 'mkdir -p /tmp/home/bin; corepack enable --install-directory /tmp/home/bin; \
    export PATH=/tmp/home/bin:$$PATH; $(1)'
endif
PNPM_INSTALL = pnpm install --frozen-lockfile

api-client: ## Regenerate packages/api-client from the gateway's openapi.json (after `make openapi`)
	$(call pnpm_run,$(PNPM_INSTALL); pnpm --filter @ecorise/api-client generate)

api-client-check: ## Check the TypeScript client: generated code current, typecheck, lint, test
	$(call pnpm_run,$(PNPM_INSTALL); pnpm check-generated; pnpm typecheck; pnpm lint; pnpm test)

# --- Apps (apps/client, packages/ui; Expo for iOS, Android and web) -----------------------------
APP_PACKAGES     = --filter @ecorise/ui --filter @ecorise/client
# Local test builds talk to the stack on this machine over http; a release build needs
# EXPO_PUBLIC_API_URL=https://... and fails without it (apps/client/api-url.js).
APP_LOCAL_BUILD  = ECORISE_LOCAL_API=1 EXPO_PUBLIC_API_URL=http://localhost:8080
# Keep the tag's version equal to @playwright/test in apps/client/package.json (CI checks it).
PLAYWRIGHT_IMAGE ?= mcr.microsoft.com/playwright:v1.66.1-noble@sha256:6e51ecafc37cbc4a35e851b5610767561f89e7f0de7d2e91032b74a24f854199

app-check: ## Typecheck, lint and unit-test the apps (packages/ui, apps/client)
	$(call pnpm_run,$(PNPM_INSTALL); pnpm $(APP_PACKAGES) typecheck; pnpm $(APP_PACKAGES) lint; pnpm $(APP_PACKAGES) test)

app-build: ## Local test export against the stack: web (apps/client/dist) and iOS/Android bundles (dist-native)
	$(call pnpm_run,$(PNPM_INSTALL); cd apps/client; export CI=1 $(APP_LOCAL_BUILD); pnpm build; pnpm build:native)

app-web: ## Run the app on web with live reload, http://localhost:8081 (gateway: EXPO_PUBLIC_API_URL)
	$(MAKE) --no-print-directory _app-web NODE_DOCKER_ARGS="$(NODE_DOCKER_ARGS) -p 8081:8081 -e EXPO_PUBLIC_API_URL"

_app-web:
	$(call pnpm_run,$(PNPM_INSTALL); cd apps/client; CI=1 pnpm web)

# Fast click-through: a web export served by nginx (no Metro, no file watching, so no slow reloads
# over the /mnt/c mount). Code changes need another `make app-preview`: it exports to
# dist-preview/next while the old version keeps being served from dist-preview/current, and swaps
# only after a good build. The container is replaced because a bind mount follows the old folder.
APP_PREVIEW_IMAGE ?= nginx:1.27-alpine
# The gateway's dev CORS allows only :8081; change the port only for a quick look.
APP_PREVIEW_PORT  ?= 8081
# Another name (and port) runs a second preview from another checkout, without replacing this one.
APP_PREVIEW_NAME  ?= ecorise-app-preview
APP_PREVIEW_DIR    = $(CURDIR)/apps/client/dist-preview

app-preview: ## Build the web export, serve it on http://localhost:8081 (detached; stop: make app-preview-down)
	$(call pnpm_run,$(PNPM_INSTALL); cd apps/client; rm -rf dist-preview/next dist-preview/old; \
	  export CI=1 $(APP_LOCAL_BUILD); pnpm build:preview)
	-@docker rm -f $(APP_PREVIEW_NAME) >/dev/null 2>&1
	@cd "$(APP_PREVIEW_DIR)" && if [ -d current ]; then mv current old; fi && mv next current
	docker run -d --rm --name $(APP_PREVIEW_NAME) -p 127.0.0.1:$(APP_PREVIEW_PORT):8081 --user 101:101 --read-only \
	  --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
	  -v "$(APP_PREVIEW_DIR)/current":/usr/share/nginx/html:ro \
	  -v "$(CURDIR)/apps/client/preview/nginx.conf":/etc/nginx/nginx.conf:ro $(APP_PREVIEW_IMAGE)
	@rm -rf "$(APP_PREVIEW_DIR)/old"
	@echo "App on http://localhost:$(APP_PREVIEW_PORT) (gateway :8080 must be up: make stack-up). Stop: make app-preview-down"

app-preview-down: ## Stop the app preview container
	-docker rm -f $(APP_PREVIEW_NAME)

# The stack's gateway allows the web origin (http://localhost:8081) by default (docker-compose.yml).
app-e2e: ## Web end-to-end smoke test (Playwright) against the stack on :8080; E2E_SCREENSHOTS=<dir> keeps screenshots
	$(call pnpm_run,$(PNPM_INSTALL); cd apps/client; export CI=1 $(APP_LOCAL_BUILD); pnpm build)
ifneq ($(HAVE_PNPM),)
	cd apps/client && CI=1 pnpm e2e
else
	docker run --rm --network host --ipc host --user "$$(id -u):$$(id -g)" -e HOME=/tmp -e CI=1 \
	  -e E2E_SCREENSHOTS -e BBT_ADMIN_EMAIL -e BBT_ADMIN_PASSWORD -v "$(CURDIR)":/repo -w /repo/apps/client $(PLAYWRIGHT_IMAGE) node_modules/.bin/playwright test
endif

app-icons: ## Regenerate the app icon and favicon (apps/client/assets) from mark.svg and the tokens
	$(call pnpm_run,$(PNPM_INSTALL))
ifneq ($(HAVE_PNPM),)
	cd apps/client && node scripts/icons.mjs
else
	docker run --rm --network none --ipc host --user "$$(id -u):$$(id -g)" -e HOME=/tmp \
	  -v "$(CURDIR)":/repo -w /repo/apps/client $(PLAYWRIGHT_IMAGE) node scripts/icons.mjs
endif

# Black-box API tests. Defaults target the local stack with its dev super admin; for any other
# environment set BBT_BASE_URL, BBT_ADMIN_EMAIL and BBT_ADMIN_PASSWORD in the environment.
BBT_BASE_URL       ?= http://localhost:8080
BBT_ADMIN_EMAIL    ?= superadmin@example.com
BBT_ADMIN_PASSWORD ?= $(shell sed -n 's/^SUPER_ADMIN_PASSWORD: *"\(.*\)"/\1/p' services/auth-service/config.yml)
export BBT_BASE_URL BBT_ADMIN_EMAIL BBT_ADMIN_PASSWORD

blackbox: ## Run the black-box API suites (BBT_BASE_URL, BBT_ADMIN_*; ARGS="-k auth --tags smoke")
	cd tests/blackbox && poetry install -q --no-interaction --with dev && poetry run python -m bbt $(ARGS)

seed: ## FAKE DATA for the local stack: catalogue, ~40 fake people logging and cheering today (docs/development.md)
	cd tests/blackbox && poetry install -q --no-interaction --with dev && poetry run python dev_seed.py seed $(ARGS)

seed-clean: ## Delete the seed's fake people, retire its activities (ARGS=--purge-test-data: e2e/QA leftovers too)
	cd tests/blackbox && poetry install -q --no-interaction --with dev && poetry run python dev_seed.py clean $(ARGS)

blackbox-test: ## Unit-test the black-box runner itself
	cd tests/blackbox && poetry install -q --no-interaction --with dev && poetry run pytest -q && poetry run ruff check .

# --- Kubernetes (minikube) ---------------------------------------------------------------------
K8S_PROFILE ?= ecorise
K8S_NS      ?= ecorise
K8S_OVERLAY ?= infra/k8s/overlays/minikube
K8S_PORT    ?= 8090
K8S_APPS    := auth-service activity-service community-service api-gateway
K8S_DBS     := auth-service activity-service community-service
KUBECTL     := kubectl --context $(K8S_PROFILE)

k8s-start: ## Start the minikube cluster (docker driver, ingress addon)
	minikube start -p $(K8S_PROFILE) --driver=docker --cpus=4 --memory=6g --addons=ingress,metrics-server

k8s-images: ## Build the service and migration images and load them into minikube
	@set -e; for s in $(K8S_APPS); do \
	  docker build -q -t ecorise/$$s:dev --build-arg SERVICE=$$s services; \
	done; for s in $(K8S_DBS); do \
	  docker build -q -t ecorise/$$s-migrations:dev -f services/Dockerfile.migrations --build-arg SERVICE=$$s services; \
	done; for s in $(K8S_APPS); do echo "loading $$s"; minikube -p $(K8S_PROFILE) image load --overwrite ecorise/$$s:dev; done; \
	for s in $(K8S_DBS); do echo "loading $$s-migrations"; minikube -p $(K8S_PROFILE) image load --overwrite ecorise/$$s-migrations:dev; done

k8s-secrets: ## Create the Secrets in the cluster (random passwords, JWT keys from `make keys`)
	KUBE_CONTEXT=$(K8S_PROFILE) infra/k8s/scripts/secrets.sh $(K8S_NS)

k8s-deploy: ## Apply the manifests and wait until everything is ready
	$(KUBECTL) -n $(K8S_NS) delete job -l app.kubernetes.io/part-of=ecorise --ignore-not-found --wait=true
	@# Renamed to community-service (ADR 0013); apply doesn't prune, so the old pod would keep consuming the
	@# same queue. Foreground: wait until it's gone. Remove once no cluster predates the rename.
	$(KUBECTL) -n $(K8S_NS) delete deployment/leaderboard-service service/leaderboard-service \
	  --ignore-not-found --cascade=foreground --wait=true
	$(KUBECTL) apply -k $(K8S_OVERLAY)
	$(KUBECTL) -n $(K8S_NS) rollout restart deployment $(K8S_APPS)
	$(KUBECTL) -n $(K8S_NS) wait --for=condition=complete job --all --timeout=600s
	$(KUBECTL) -n $(K8S_NS) rollout status deployment --timeout=600s

k8s-up: k8s-images k8s-secrets k8s-deploy ## Build, load, create Secrets and deploy (cluster must be running)

k8s-status: ## Show pods, jobs and the ingress
	$(KUBECTL) -n $(K8S_NS) get pods,jobs,ingress

k8s-port-forward: ## Expose the ingress on localhost:$(K8S_PORT) (Ctrl-C to stop)
	$(KUBECTL) -n ingress-nginx port-forward svc/ingress-nginx-controller $(K8S_PORT):80

k8s-blackbox: ## Run the black-box suites against the cluster, through the ingress
	@set -e; \
	$(KUBECTL) -n ingress-nginx port-forward svc/ingress-nginx-controller $(K8S_PORT):80 >/dev/null 2>&1 & pf=$$!; \
	trap "kill $$pf" EXIT; sleep 3; \
	export BBT_BASE_URL=http://localhost:$(K8S_PORT); \
	export BBT_ADMIN_EMAIL="$$($(KUBECTL) -n $(K8S_NS) get secret ecorise-app -o jsonpath='{.data.SUPER_ADMIN_EMAIL}' | base64 -d)"; \
	export BBT_ADMIN_PASSWORD="$$($(KUBECTL) -n $(K8S_NS) get secret ecorise-app -o jsonpath='{.data.SUPER_ADMIN_PASSWORD}' | base64 -d)"; \
	cd tests/blackbox && poetry install -q --no-interaction --with dev && poetry run python -m bbt $(ARGS)

k8s-delete: ## Delete everything EcoRise in the cluster, data and Secrets included
	$(KUBECTL) delete namespace $(K8S_NS) --ignore-not-found

k8s-stop: ## Stop the minikube cluster (keeps its state)
	minikube stop -p $(K8S_PROFILE)

keys: ## Generate the dev JWT key pair (auth signs, community verifies). FORCE=1 replaces existing keys
	@if [ -f services/auth-service/keys/private.pem ] && [ -z "$(FORCE)" ]; then \
	  echo "keys already exist; run 'make keys FORCE=1' to replace them"; exit 1; fi
	mkdir -p services/auth-service/keys services/community-service/keys
	openssl genrsa -out services/auth-service/keys/private.pem 4096
	openssl rsa -in services/auth-service/keys/private.pem -pubout -out services/auth-service/keys/public.pem
	cp services/auth-service/keys/public.pem services/community-service/keys/public.pem
	@# Dev-only keys: the containers run as uid 10001, not as you, and must be able to read them.
	chmod 644 services/auth-service/keys/*.pem services/community-service/keys/public.pem
