#!/usr/bin/env bash
# Checks apps/client/preview/nginx.conf (make app-preview) in a real nginx: the app's routes answer
# 200, and without index.html a 503 page that reloads itself, never nginx's own 500 or 403.
set -euo pipefail

cd "$(dirname "$0")/../.."
image=$(sed -n 's/^APP_PREVIEW_IMAGE ?= //p' Makefile)
root=$(mktemp -d)
chmod 755 "$root"
name=preview-nginx-test-$$
trap 'docker rm -f "$name" >/dev/null 2>&1 || true; rm -rf "$root"' EXIT

echo "<p>app</p>" > "$root/index.html"
chmod 644 "$root/index.html"
docker run -d --name "$name" -p 127.0.0.1::8081 --user 101:101 --read-only --tmpfs /tmp \
  -v "$root":/usr/share/nginx/html:ro \
  -v "$PWD/apps/client/preview/nginx.conf":/etc/nginx/nginx.conf:ro "$image" >/dev/null
url=http://$(docker port "$name" 8081/tcp)
curl -s -o /dev/null --retry 20 --retry-delay 1 --retry-all-errors "$url/" || { docker logs "$name"; exit 1; }

# expect <status> <path> <text in the response> [<text>...]
expect() {
  local status=$1 path=$2 got text
  shift 2
  got=$(curl -si "$url$path" | tr -d '\r')
  for text in "HTTP/1.1 $status" "Content-Security-Policy: default-src 'self'" "$@"; do
    grep -qF -- "$text" <<<"$got" || { echo "FAIL $path: no '$text' in:"; echo "$got"; exit 1; }
  done
  echo "ok $status $path"
}

routes=(/ /together /reset-password /verify-email)
missing=/_expo/static/gone.js
for r in "${routes[@]}"; do expect 200 "$r" "Content-Type: text/html" "<p>app</p>"; done
rm "$root/index.html"
for r in "${routes[@]}" "$missing"; do
  expect 503 "$r" "Content-Type: text/html" "Cache-Control: no-store" "Referrer-Policy: no-referrer" \
    "X-Content-Type-Options: nosniff" 'http-equiv="refresh"' "The app is being rebuilt."
done
