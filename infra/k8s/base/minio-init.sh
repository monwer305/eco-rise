#!/bin/sh
# Prepares MinIO for profile pictures (ADR 0009); idempotent, run as a one-shot container by
# docker-compose.yml (minio-init) and Kubernetes (Job minio-init). Needs MINIO_URL,
# MINIO_ROOT_USER/PASSWORD, AVATAR_BUCKET, AVATAR_ACCESS_KEY/AVATAR_SECRET_KEY (auth-service's key).
# Prints no credentials.
set -eu

until mc alias set local "$MINIO_URL" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null 2>&1; do
  echo "waiting for MinIO"; sleep 2
done

mc mb --ignore-existing "local/$AVATAR_BUCKET"

# Anyone may GET objects under avatars/ (the URLs are random): no listing, nothing else.
cat > /tmp/public-read.json <<JSON
{"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"AWS": ["*"]},
  "Action": ["s3:GetObject"], "Resource": ["arn:aws:s3:::$AVATAR_BUCKET/avatars/*"]}]}
JSON
mc anonymous set-json /tmp/public-read.json "local/$AVATAR_BUCKET"

# auth-service's own key: read, write, list and delete in this bucket only.
cat > /tmp/avatars-rw.json <<JSON
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow", "Action": ["s3:ListBucket", "s3:GetBucketLocation"], "Resource": ["arn:aws:s3:::$AVATAR_BUCKET"]},
  {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], "Resource": ["arn:aws:s3:::$AVATAR_BUCKET/*"]}]}
JSON
mc admin policy create local ecorise-avatars-rw /tmp/avatars-rw.json
mc admin user add local "$AVATAR_ACCESS_KEY" "$AVATAR_SECRET_KEY" >/dev/null
mc admin policy attach local ecorise-avatars-rw --user "$AVATAR_ACCESS_KEY" >/dev/null 2>&1 || true  # already attached
echo "MinIO ready: bucket $AVATAR_BUCKET"
