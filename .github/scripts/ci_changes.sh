#!/usr/bin/env bash
# Which CI areas changed (the `changes` job of ci.yml; tested by test_ci_changes.sh).
# Prints key=value lines for $GITHUB_OUTPUT. EVENT is the GitHub event name: anything but
# pull_request runs everything. On a PR, HEAD is the merge commit and HEAD^1 the base tip.
# Fails open towards running: if the diff fails, everything runs. --no-renames lists both
# sides of a rename, -z keeps odd paths (non-ASCII, quotes) unquoted, so none slips through.
set -euo pipefail

declare -A hit=()
all=false
services_all=(auth-service activity-service leaderboard-service api-gateway)

classify() {
  local f=$1 svc
  case "$f" in .claude/*) return ;; esac
  # Docs, except under .github/, services/ and packages/, where they run that area.
  case "$f" in .github/* | services/* | packages/*) ;; docs/* | *.md) return ;; esac
  case "$f" in
    services/common/* | .github/* | Makefile | docker-compose*.yml | services/Dockerfile \
      | pnpm-lock.yaml | *pyproject.toml | *poetry.lock | .python-version | infra/local/*)
      all=true ;;
  esac
  for svc in "${services_all[@]}"; do
    case "$f" in services/"$svc"/*) hit[$svc]=1 ;; esac
    case "$f" in services/"$svc"/db/*) hit[db-$svc]=1 ;; esac
  done
  # The app talks to the gateway through the client: its e2e runs for those too.
  case "$f" in services/api-gateway/* | packages/api-client/*) hit[api]=1 hit[app]=1 ;; esac
  case "$f" in apps/* | packages/*) hit[app]=1 ;; esac
  case "$f" in .nvmrc | .node-version | package.json | pnpm-workspace.yaml) hit[api]=1 hit[app]=1 ;; esac
  case "$f" in monitoring/*) hit[monitoring]=1 ;; esac
  case "$f" in services/* | tests/blackbox/*) hit[blackbox]=1 ;; esac
  # Event contracts: eco_common tests them; activity and leaderboard consume the events.
  case "$f" in contracts/*) hit[contracts]=1 hit[activity-service]=1 hit[leaderboard-service]=1 ;; esac
}

if [ "${EVENT:-}" != "pull_request" ]; then
  all=true
elif list=$(mktemp) && git diff --no-renames --name-only -z HEAD^1 HEAD > "$list"; then
  while IFS= read -r -d '' f; do classify "$f"; done < "$list"
else
  echo "::warning::could not diff the PR against its base: running everything" >&2
  all=true
fi

on() { [ "$all" = true ] || [ -n "${hit[$1]:-}" ]; }
# Test database per service (TEST_DATABASE_URL; Flyway's settings: services/<svc>/db/flyway.toml).
declare -A db=(
  [auth-service]='"db":"auth_service_test","db_user":"auth_user1","db_password":"Auth123"'
  [activity-service]='"db":"activity_service_test","db_user":"activity_user","db_password":"activity_pass"'
  [leaderboard-service]='"db":"leaderboard_test","db_user":"leaderboard_user","db_password":"leaderboard_pass"'
  [api-gateway]='"db":""'
)
services=() migrations=()
for svc in "${services_all[@]}"; do
  if on "$svc"; then services+=("{\"service\":\"$svc\",${db[$svc]}}"); fi
  if [ "$svc" != api-gateway ] && on "db-$svc"; then migrations+=("\"$svc\""); fi
done
join() { local IFS=,; echo "[$*]"; }
echo "all=$all"
echo "services=$(join "${services[@]+"${services[@]}"}")"
echo "migrations=$(join "${migrations[@]+"${migrations[@]}"}")"
for area in api app monitoring blackbox contracts; do
  if on "$area"; then echo "$area=true"; else echo "$area=false"; fi
done
