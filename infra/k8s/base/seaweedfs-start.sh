#!/bin/sh
# Object storage for profile pictures (ADR 0009): SeaweedFS with its S3 gateway. Used as the
# container command by docker-compose.yml (service seaweedfs) and Kubernetes (seaweedfs.yaml).
#
# Needs AVATAR_BUCKET, AVATAR_ACCESS_KEY and AVATAR_SECRET_KEY (auth-service's key) in the
# environment. It writes the S3 identities file from them at start (never committed, mode 0600,
# under /tmp), with two identities:
#   anonymous     Read on the bucket: GET an object by its key; no listing, no writes
#   auth-service  Read, Write, List on the bucket only (put, delete, list a prefix to delete it)
# Master, volume and filer listen on 127.0.0.1 only. The S3 gateway (HTTP 8334, and its gRPC
# 18334, which can rewrite the identities and has no authentication) listens on
# SEAWEEDFS_S3_BIND: 127.0.0.1 by default (Kubernetes: the nginx proxy is a second container in
# the pod); compose sets 0.0.0.0 because SeaweedFS is alone with its proxy on an internal network
# (docker-compose.yml). Iceberg (8181), Lance (9101) and the embedded IAM API are switched off.
# The only port anyone else reaches is the proxy's 8333, which passes signed requests through
# and allows anonymous ones only to GET/HEAD a picture (seaweedfs-s3-proxy.conf).
# The bucket is created here, once the server is up (idempotent); /tmp/seaweedfs/ready marks it
# done, for the health/readiness checks. Prints no credentials.
set -eu

if [ "$(id -u)" = "0" ]; then
  # Docker volumes start root-owned: hand /data to the image's seaweed user (only when it isn't
  # theirs yet: never a recursive chown on every start), then drop root.
  if [ "$(stat -c %U /data)" != "seaweed" ]; then chown -R seaweed:seaweed /data; fi
  exec su-exec seaweed "$0" "$@"
fi

# The identities file is JSON built from these: refuse anything that could break out of a string.
for value in "$AVATAR_BUCKET" "$AVATAR_ACCESS_KEY" "$AVATAR_SECRET_KEY"; do
  case "$value" in
    "" | *[!A-Za-z0-9._~+=-]*)
      echo "AVATAR_BUCKET, AVATAR_ACCESS_KEY and AVATAR_SECRET_KEY must be non-empty and use only A-Z a-z 0-9 . _ ~ + = -" >&2
      exit 64 ;;
  esac
done
case "${SEAWEEDFS_S3_BIND:-127.0.0.1}" in
  127.0.0.1 | 0.0.0.0) ;;
  *) echo "SEAWEEDFS_S3_BIND must be 127.0.0.1 or 0.0.0.0" >&2; exit 64 ;;
esac
export HOME="${HOME:-/tmp}"  # weed shell keeps its history there

umask 077
STATE=/tmp/seaweedfs
mkdir -p "$STATE"
rm -f "$STATE/ready"

cat > "$STATE/s3.json" <<JSON
{"identities": [
  {"name": "anonymous", "actions": ["Read:$AVATAR_BUCKET"]},
  {"name": "auth-service",
   "credentials": [{"accessKey": "$AVATAR_ACCESS_KEY", "secretKey": "$AVATAR_SECRET_KEY"}],
   "actions": ["Read:$AVATAR_BUCKET", "Write:$AVATAR_BUCKET", "List:$AVATAR_BUCKET"]}
]}
JSON

weed server -dir=/data -ip=127.0.0.1 -ip.bind=127.0.0.1 \
  -master.volumeSizeLimitMB=64 -volume.max=0 \
  -s3 -s3.port=8334 -s3.ip.bind="${SEAWEEDFS_S3_BIND:-127.0.0.1}" -s3.config="$STATE/s3.json" \
  -s3.port.iceberg=0 -s3.port.lance=0 -s3.iam=false &
pid=$!
trap 'kill -TERM "$pid" 2>/dev/null; wait "$pid"; exit $?' TERM INT

until echo "s3.bucket.create -name $AVATAR_BUCKET" | weed shell -master=127.0.0.1:9333 2>&1 \
    | grep -qE "created bucket|already exists"; do
  kill -0 "$pid" 2>/dev/null || { echo "SeaweedFS stopped before the bucket was created" >&2; exit 1; }
  echo "waiting for SeaweedFS to create bucket $AVATAR_BUCKET"
  sleep 2
done
touch "$STATE/ready"
echo "SeaweedFS ready: bucket $AVATAR_BUCKET"
wait "$pid"
