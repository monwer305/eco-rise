#!/bin/bash
# Runs once, on the first start of an empty Postgres volume (docker-entrypoint-initdb.d).
# Creates one login and one database per service from the ecorise-db Secret, so no password
# is written in this file.
set -euo pipefail

create() {
  local user="$1" password="$2" database="$3"
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
       -v user="$user" -v password="$password" -v database="$database" <<'SQL'
CREATE ROLE :"user" LOGIN PASSWORD :'password';
CREATE DATABASE :"database" OWNER :"user";
SQL
}

create "$AUTH_DB_USER" "$AUTH_DB_PASSWORD" "$AUTH_DB_NAME"
create "$ACTIVITY_DB_USER" "$ACTIVITY_DB_PASSWORD" "$ACTIVITY_DB_NAME"
create "$LEADERBOARD_DB_USER" "$LEADERBOARD_DB_PASSWORD" "$LEADERBOARD_DB_NAME"
