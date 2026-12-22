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

.DEFAULT_GOAL := help
.PHONY: help require-service install install-all test test-all lint lint-all \
        format migrate run deps-up deps-down keys

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | \
	  awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'
	@echo ""
	@echo "  Services: $(SERVICES)"
	@echo "  Example:  make test SERVICE=activity-service"

require-service:
	@if [ -z "$(SERVICE)" ]; then echo "SERVICE is required, e.g. SERVICE=auth-service"; exit 1; fi
	@if [ ! -d "$(SVC_DIR)" ]; then echo "Unknown service: $(SERVICE)"; exit 1; fi

install: require-service ## Install deps (incl. dev) for SERVICE
	cd $(SVC_DIR) && poetry install --no-interaction --with dev

install-all: ## Install deps for every service
	@for s in $(SERVICES); do echo "==> $$s"; (cd services/$$s && poetry install --no-interaction --with dev) || exit 1; done

test: require-service ## Run pytest for SERVICE
	cd $(SVC_DIR) && poetry run pytest

test-all: ## Run pytest for every service and eco_common
	@for s in $(SERVICES) common; do echo "==> $$s"; (cd services/$$s && poetry run pytest -q) || exit 1; done

lint: require-service ## Run ruff + pylint (errors only) for SERVICE, as CI does
	cd $(SVC_DIR) && poetry run ruff check app && poetry run pylint app --errors-only

lint-all: ## Lint every service
	@for s in $(SERVICES); do echo "==> $$s"; $(MAKE) --no-print-directory lint SERVICE=$$s || exit 1; done

format: require-service ## Format SERVICE with black + ruff --fix
	cd $(SVC_DIR) && poetry run black app tests && poetry run ruff check --fix app tests

migrate: require-service ## Apply Alembic migrations for SERVICE (CONFIG=config.yml)
	cd $(SVC_DIR) && CONFIG_FILE=$(CONFIG) poetry run alembic upgrade head

run: require-service ## Run SERVICE with uvicorn --reload on its conventional port
	cd $(SVC_DIR) && CONFIG_FILE=$(CONFIG) poetry run uvicorn app.main:app --reload --port $(PORT_$(SERVICE))

deps-up: ## Start Redis, RabbitMQ and MailHog for local dev
	docker compose -f docker-compose.deps.yml up -d

deps-down: ## Stop local dev dependencies
	docker compose -f docker-compose.deps.yml down

keys: ## Generate a dev RSA key pair for auth-service (does not overwrite)
	@if [ -f services/auth-service/keys/private.pem ]; then echo "keys already exist; delete them first to regenerate"; exit 1; fi
	mkdir -p services/auth-service/keys
	openssl genrsa -out services/auth-service/keys/private.pem 4096
	openssl rsa -in services/auth-service/keys/private.pem -pubout -out services/auth-service/keys/public.pem
	cp services/auth-service/keys/public.pem services/leaderboard-service/keys/public.pem
