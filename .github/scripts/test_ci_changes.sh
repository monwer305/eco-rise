#!/usr/bin/env bash
# Self-test for ci_changes.sh: builds throwaway git repos with a base commit and a change
# commit, runs the classifier on them and checks its output. Run: .github/scripts/test_ci_changes.sh
set -euo pipefail
script=$(cd "$(dirname "$0")" && pwd)/ci_changes.sh
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fails=0

# check <name> <expected output line...>: commits `base`, then `change`, and runs the classifier.
check() {
  local name=$1; shift
  local repo="$work/$name" out want
  git init -q "$repo"
  (cd "$repo" && base && git add -A && git -c user.name=t -c user.email=t@t commit -qm base \
    && change && git add -A && git -c user.name=t -c user.email=t@t commit -qm change)
  out=$(cd "$repo" && EVENT=pull_request "$script")
  for want in "$@"; do
    if ! grep -qxF -- "$want" <<< "$out"; then
      echo "FAIL $name: expected '$want', got:"; printf '%s\n' "$out"; fails=$((fails + 1)); return
    fi
  done
  echo "ok   $name"
}
mk() { mkdir -p "$(dirname "$1")" && echo x > "$1"; }
base() { mk README.md; mk services/common/eco_common/x.py; mk services/leaderboard-service/app/old.py; }

change() { git mv services/common/eco_common/x.py docs.md; }
check rename-out-of-common all=true
change() { mk "services/common/eco_common/é \"q\".py"; }
check non-ascii-path all=true
change() { git rm -q services/leaderboard-service/app/old.py; }
check deletion all=false blackbox=true migrations=[] app=false \
  'services=[{"service":"leaderboard-service","db":"leaderboard_test","db_user":"leaderboard_user","db_password":"leaderboard_pass"}]'
change() { mk docs/x.md; mk .claude/agents/x.md; mk apps/client/NOTES.md; echo y >> README.md; }
check docs-only all=false services=[] migrations=[] api=false app=false monitoring=false blackbox=false contracts=false
change() { mk services/auth-service/README.md; }
check markdown-under-services all=false blackbox=true \
  'services=[{"service":"auth-service","db":"auth_service_test","db_user":"auth_user1","db_password":"Auth123"}]'
change() { mk contracts/events/x.json; }
check contracts all=false contracts=true blackbox=false migrations=[] \
  'services=[{"service":"activity-service","db":"activity_service_test","db_user":"activity_user","db_password":"activity_pass"},{"service":"leaderboard-service","db":"leaderboard_test","db_user":"leaderboard_user","db_password":"leaderboard_pass"}]'
expect_all() { if grep -qx all=true <<< "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }
expect_all push "$(cd "$work" && EVENT=push "$script")"
# On the root commit HEAD^1 doesn't exist, so the diff fails: everything must run.
out=$(cd "$work/deletion" && git checkout -q HEAD^1 && EVENT=pull_request "$script" 2>/dev/null) || true
expect_all diff-fails-open "$out"

if [ "$fails" != 0 ]; then echo "$fails failed"; exit 1; fi
echo "all passed"
