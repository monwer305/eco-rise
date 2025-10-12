# API Gateway

FastAPI-based gateway that fronts the Auth Service, Activity Service, and Leaderboard Service.

## Features

- Pass-through authentication endpoints (`/auth/login`, `/auth/register`, `/auth/refresh`).
- Public activity catalogue proxy (`/activities/`).
- Authenticated activity logging (`/activities/log`).
- Aggregated user summary combining profile, activity stats, and leaderboard placement (`/me/summary`).

## Configuration

Gateway settings are loaded from `config.yml` (or `CONFIG_FILE`). Example:

```yaml
APP_NAME: "EcoRise Gateway"
DEBUG: false
AUTH_SERVICE_URL: "http://localhost:8000"
ACTIVITY_SERVICE_URL: "http://localhost:8004"
LEADERBOARD_SERVICE_URL: "http://localhost:8005"
REQUEST_TIMEOUT_SECONDS: 10.0
```

## Running locally

```bash
cd services/api-gateway
poetry install
CONFIG_FILE=config.yml poetry run uvicorn app.main:app --reload --port 8080
```

Health check: `GET /health`

### Running behind Nginx

An optional `nginx/` folder contains a reverse-proxy config that fronts the
gateway at `/api/` and exposes each microservice under `/services/...`. Build
the Nginx image with `docker build -t eco-nginx ./nginx` or plug the provided
snippet into your compose stack so the gateway can evolve alongside an edge
proxy.

## Tests

```bash
poetry run pytest
```
