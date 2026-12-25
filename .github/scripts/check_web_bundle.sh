#!/usr/bin/env bash
# A release web export talks to the given gateway, not to the local stack.
# Usage: check_web_bundle.sh <export directory> <gateway URL>
set -euo pipefail
dir=$1 url=$2
[ -n "$url" ] || { echo "::error::no gateway URL given"; exit 1; }
[ -f "$dir/index.html" ] || { echo "::error::$dir has no web export"; exit 1; }
grep -rqF --include='*.js' -- "$url" "$dir" \
  || { echo "::error::the bundle doesn't contain the gateway URL $url"; exit 1; }
if grep -rlF -- "http://localhost:8080" "$dir"; then
  echo "::error::the files above contain http://localhost:8080 (the local stack)"; exit 1
fi
echo "ok: the bundle in $dir uses $url and not the local stack"
