#!/usr/bin/env bash
# Pull a Docker image, trying three times: Docker Hub answers 502 now and then, and `docker run`
# doesn't retry. Usage: pull_image.sh <image>
set -euo pipefail
for wait in 10 30 0; do
  if docker pull --quiet "$1"; then exit 0; fi
  echo "::warning::couldn't pull $1"
  sleep "$wait"
done
exit 1
