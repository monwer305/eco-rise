#!/usr/bin/env bash
# Create the Secrets EcoRise needs in a namespace, if they don't exist yet:
#   ecorise-db   Postgres superuser + one login/database per service
#   ecorise-app  RabbitMQ login, INTERNAL_SECRET, super admin account
#   ecorise-storage  MinIO root login + auth-service's bucket-only key (profile pictures)
#   jwt-keys     auth-service's RS256 key pair, from services/auth-service/keys (make keys)
# Passwords are random and live only in the cluster; nothing is written to disk or printed.
# Read one back with: kubectl -n NS get secret ecorise-app -o jsonpath='{.data.KEY}' | base64 -d
# The kubectl context is $KUBE_CONTEXT if set, otherwise the current one.
set -euo pipefail

NS="${1:-ecorise}"
kubectl() { command kubectl ${KUBE_CONTEXT:+--context "$KUBE_CONTEXT"} "$@"; }
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
KEYS="$ROOT/services/auth-service/keys"
ADMIN_EMAIL="${SUPER_ADMIN_EMAIL:-superadmin@example.com}"

rand() { python3 -c 'import secrets; print(secrets.token_urlsafe(24))'; }
exists() { kubectl -n "$NS" get secret "$1" >/dev/null 2>&1; }

kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl create namespace "$NS" >/dev/null

if exists ecorise-db; then echo "secret/ecorise-db exists, kept"; else
  kubectl -n "$NS" create secret generic ecorise-db \
    --from-literal=POSTGRES_PASSWORD="$(rand)" \
    --from-literal=AUTH_DB_NAME=auth_service_db \
    --from-literal=AUTH_DB_USER=auth_user \
    --from-literal=AUTH_DB_PASSWORD="$(rand)" \
    --from-literal=ACTIVITY_DB_NAME=activity_service_db \
    --from-literal=ACTIVITY_DB_USER=activity_user \
    --from-literal=ACTIVITY_DB_PASSWORD="$(rand)" \
    --from-literal=LEADERBOARD_DB_NAME=leaderboard \
    --from-literal=LEADERBOARD_DB_USER=leaderboard_user \
    --from-literal=LEADERBOARD_DB_PASSWORD="$(rand)"
fi

if exists ecorise-app; then echo "secret/ecorise-app exists, kept"; else
  # The super admin password must pass auth-service's policy (upper, lower, digit, symbol).
  kubectl -n "$NS" create secret generic ecorise-app \
    --from-literal=RABBITMQ_USER=ecorise \
    --from-literal=RABBITMQ_PASSWORD="$(rand)" \
    --from-literal=INTERNAL_SECRET="$(rand)" \
    --from-literal=SUPER_ADMIN_EMAIL="$ADMIN_EMAIL" \
    --from-literal=SUPER_ADMIN_PASSWORD="Aa1!$(rand)"
fi

if exists ecorise-storage; then echo "secret/ecorise-storage exists, kept"; else
  kubectl -n "$NS" create secret generic ecorise-storage \
    --from-literal=MINIO_ROOT_USER=ecorise-root \
    --from-literal=MINIO_ROOT_PASSWORD="$(rand)" \
    --from-literal=AVATAR_STORAGE_ACCESS_KEY_ID=ecorise-auth \
    --from-literal=AVATAR_STORAGE_SECRET_ACCESS_KEY="$(rand)"
fi

if exists jwt-keys; then echo "secret/jwt-keys exists, kept"; else
  if [[ ! -f "$KEYS/private.pem" || ! -f "$KEYS/public.pem" ]]; then
    echo "No JWT keys in $KEYS: run 'make keys' first" >&2; exit 1
  fi
  kubectl -n "$NS" create secret generic jwt-keys \
    --from-file=private.pem="$KEYS/private.pem" --from-file=public.pem="$KEYS/public.pem"
fi
