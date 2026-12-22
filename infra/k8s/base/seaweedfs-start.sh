#!/bin/sh
# Object storage for profile pictures (ADR 0009): SeaweedFS with its S3 gateway. Used as the
# container command by docker-compose.yml (service seaweedfs) and Kubernetes (seaweedfs.yaml).
#
# Needs AVATAR_BUCKET, AVATAR_ACCESS_KEY and AVATAR_SECRET_KEY (auth-service's key) in the
# environment. It writes the S3 identities file from them at start (never committed, mode 0600,
# under /tmp), with two identities:
#   anonymous     Read on the bucket: GET an object by its key; no listing, no writes
#   auth-service  Read, Write, List on the bucket only (put, delete, list a prefix to delete it)
# Master, volume and filer listen on 127.0.0.1 only: their HTTP/gRPC APIs have no
# authentication, so only the S3 port (8333, signed requests or anonymous reads) is reachable.
# The bucket is created here, once the server is up (idempotent); /tmp/seaweedfs/ready marks it
# done, for the health/readiness checks. Prints no credentials.
set -eu

if [ "$(id -u)" = "0" ]; then
  # Docker volumes start root-owned: hand /data to the image's seaweed user, then drop root.
  chown -R seaweed:seaweed /data
  exec su-exec seaweed "$0" "$@"
fi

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
  -s3 -s3.port=8333 -s3.ip.bind=0.0.0.0 -s3.config="$STATE/s3.json" &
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
