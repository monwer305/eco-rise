# EcoRise Nginx Front Door

Reverse-proxy configuration that fronts the FastAPI gateway while still allowing
direct access to individual microservices when needed.

## Layout

- `Dockerfile` – Builds a tiny Nginx image that copies the custom config.
- `nginx.conf` – Defines upstreams for `api-gateway`, `auth-service`,
  `activity-service`, and `leaderboard-service`.

## Routes

- `GET/POST /api/...` → proxied to the FastAPI gateway (`api-gateway:8000`).
- `GET/POST /services/auth/...` → direct proxy to the Auth Service.
- `GET/POST /services/activities/...` → direct proxy to the Activity Service.
- `GET/POST /services/leaderboard/...` → direct proxy to the Leaderboard Service.
- `GET /health` → lightweight health response served by Nginx.

The `/api/` prefix keeps existing gateway paths (for example, `/api/auth/login`)
while the `/services/...` prefixes make it easy to bypass the gateway if you
split the services out behind the proxy.

## Running with Docker Compose

Minimal example that layers Nginx in front of containers exposing the services:

```yaml
services:
  nginx:
    build:
      context: ./nginx
    ports:
      - "8080:80"
    depends_on:
      - api-gateway
      - auth-service
      - activity-service
      - leaderboard-service

  api-gateway:
    build:
      context: ./api-gateway
    environment:
      CONFIG_FILE: /app/config.yml
      AUTH_SERVICE_URL: http://auth-service:8000
      ACTIVITY_SERVICE_URL: http://activity-service:8000
      LEADERBOARD_SERVICE_URL: http://leaderboard-service:8000
    expose:
      - "8000"

  auth-service:
    build:
      context: ./auth-service
    environment:
      CONFIG_FILE: /app/config.ci.yml
      APP_HOST: 0.0.0.0
      APP_PORT: 8000
    expose:
      - "8000"

  activity-service:
    build:
      context: ./activity-service
    environment:
      CONFIG_FILE: /app/config.ci.yml
    expose:
      - "8000"

  leaderboard-service:
    build:
      context: ./leaderboard-service
    environment:
      CONFIG_FILE: /app/config.ci.yml
    expose:
      - "8000"
```

Start with:

```bash
docker compose -f docker-compose.yml -f compose.services.yml up
```

Where `compose.services.yml` contains the snippet above (mix it into your own
compose layout as needed). With that running:

- Gateway routes: `http://localhost:8080/api/...`
- Direct services: `http://localhost:8080/services/<service>/...`

Be sure to adjust environment variables and ports if your services expose
different ports in production.
