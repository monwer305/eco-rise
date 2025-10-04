# 🌍 Green Planet — Monorepo

Monorepo for Green Planet distributed system.

## Structure
- services/
  - auth-service (RS256/JWKS enabled)
  - activity-service
  - leaderboard-service
  - api-gateway
  - frontend
- infra/ (k8s, terraform, ci-cd)
- monitoring/ (prometheus, grafana)
- docker-compose.yml

## Run (dev)
```bash
docker-compose up --build
```
