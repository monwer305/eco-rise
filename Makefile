# EcoRise developer commands.
# Most targets act on one service: `make test SERVICE=auth-service`.
# `*-all` targets loop over every Python service.

SERVICES  := auth-service activity-service leaderboard-service api-gateway
SERVICE   ?=
SVC_DIR    = services/$(SERVICE)
CONFIG    ?= config.yml

# Local port convention (matches config.yml files and services/test.http)
PORT_auth-service        := 8000
PORT_activity-service    := 8004
PORT_leaderboard-service := 8005
PORT_api-gateway         := 8080

# Test database per service, for TEST_DATABASE_URL: <test db> <user> <password>. Dev-only
# values; Flyway's own settings live in services/<svc>/db/flyway.toml.
DB_auth-service        := auth_service_test     auth_user1       Auth123
DB_activity-service    := activity_service_test activity_user    activity_pass
DB_leaderboard-service := leaderboard_test      leaderboard_user leaderboard_pass
DB_SERVICES            := auth-service activity-service leaderboard-service

POSTGRES_PORT ?= 5432
DEPS_COMPOSE   = docker compose -f docker-compose.deps.yml
db_field       = $(word $(1),$(DB_$(SERVICE)))
# $(call flyway,<flyway args...>): run Flyway with SERVICE's db/flyway.toml against the compose Postgres
flyway         = $(DEPS_COMPOSE) run --rm -T -v "$(CURDIR)/$(SVC_DIR)/db:/flyway/project:ro" flyway $(1)
TEST_DATABASE_URL = postgresql+psycopg://$(call db_field,2):$(call db_field,3)@localhost:$(POSTGRES_PORT)/$(call db_field,1)

.DEFAULT_GOAL := help
.PHONY: help require-service require-db-service install install-all test test-all lint lint-all \
        format migrate migrate-all migrate-info test-db run deps-up deps-down deps-reset \
        stack-up stack-down stack-logs keys

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | \
	  awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'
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
	docker compose up -d --build --wait

stack-down: ## Stop the full Docker stack (add ARGS=-v to delete its data)
	docker compose down $(ARGS)

stack-logs: ## Follow logs of the full Docker stack
	docker compose logs -f --tail=100

keys: ## Generate the dev JWT key pair (auth signs, leaderboard verifies). FORCE=1 replaces existing keys
	@if [ -f services/auth-service/keys/private.pem ] && [ -z "$(FORCE)" ]; then \
	  echo "keys already exist; run 'make keys FORCE=1' to replace them"; exit 1; fi
	mkdir -p services/auth-service/keys services/leaderboard-service/keys
	openssl genrsa -out services/auth-service/keys/private.pem 4096
	openssl rsa -in services/auth-service/keys/private.pem -pubout -out services/auth-service/keys/public.pem
	cp services/auth-service/keys/public.pem services/leaderboard-service/keys/public.pem
