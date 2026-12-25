#!/usr/bin/env bash
# Carries an existing local Docker stack over the rename of leaderboard-service to
# community-service (ADR 0013). Used by `make stack-up` and `make stack-down`; does nothing once
# there is nothing left to carry over. Usage: community-rename.sh keys|container...
#
# Remove this script and its calls once nobody has a stack or checkout from before the rename
# (docs/development.md, "After the rename to community-service").
set -euo pipefail
cd "$(dirname "$0")/../.."

# The public key is git-ignored, so git didn't move it. Without the new directory Docker would
# create it empty and owned by root. Only ever adds the missing file; never touches existing ones.
keys() {
  local src=services/auth-service/keys/public.pem dir=services/community-service/keys
  if [ -e "$dir/public.pem" ]; then
    cmp -s "$src" "$dir/public.pem" ||
      echo "WARNING: $dir/public.pem is not auth-service's current public key: tokens will be refused. Kept as it is." >&2
    return
  fi
  if [ ! -f "$src" ]; then echo "ERROR: $src is missing (see 'make keys')" >&2; return 1; fi
  if ! mkdir -p "$dir" || ! install -m 644 "$src" "$dir/public.pem"; then
    echo "ERROR: can't write to $dir. If Docker created it as root: sudo chown \"\$USER\" $dir" >&2
    return 1
  fi
  echo "Copied auth-service's public key to $dir"
}

# Compose no longer knows the old container, so it would keep running old code and share the
# RabbitMQ queue with the new one, and keep the network from being removed. Matches this one
# service of this one project (not --remove-orphans, which takes every unknown container).
container() {
  local ids
  ids=$(docker ps -aq --filter "label=com.docker.compose.project=${COMPOSE_PROJECT_NAME:-eco-rise}" \
    --filter "label=com.docker.compose.service=leaderboard-service")
  if [ -z "$ids" ]; then return; fi
  echo "Removing the old leaderboard-service container (now community-service)"
  # Stop first, so it finishes the event it is working on. No -v: volumes are never touched.
  # shellcheck disable=SC2086  # one id per word
  docker stop $ids >/dev/null && docker rm $ids >/dev/null
}

for step in "$@"; do
  case "$step" in
    keys | container) "$step" ;;
    *) echo "usage: $0 keys|container..." >&2; exit 2 ;;
  esac
done
