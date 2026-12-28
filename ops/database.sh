#!/bin/sh
# Runs once with the official PostgreSQL initialization hook.
set -eu
export APP_PASSWORD="$(cat /run/db/password)"
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv app_password APP_PASSWORD
CREATE ROLE evidence LOGIN PASSWORD :'app_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO evidence;
CREATE EXTENSION IF NOT EXISTS vector;
SQL
unset APP_PASSWORD
