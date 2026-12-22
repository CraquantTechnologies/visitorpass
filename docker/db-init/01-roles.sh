#!/usr/bin/env bash
# Runs once, as the bootstrap superuser, when the local data volume is empty.
# Creates the two roles from docs/decisions/0006. Reset with `make db-reset`.
set -euo pipefail

psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v owner_password="$MIGRATION_DB_PASSWORD" \
  -v app_password="$APP_DB_PASSWORD" \
  -v db_name="$POSTGRES_DB" <<'SQL'
-- Owns the schema and tables and runs migrations. CREATEDB is for the local
-- test database only; the Azure owner role must not have it.
CREATE ROLE visitorpass_owner LOGIN NOSUPERUSER NOBYPASSRLS CREATEDB NOCREATEROLE
  PASSWORD :'owner_password';

-- Used by the backend. Owns nothing; table grants come from the migrations.
CREATE ROLE visitorpass_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE
  PASSWORD :'app_password';

-- The database owner also owns schema public (pg_database_owner, PostgreSQL 15+).
ALTER DATABASE :"db_name" OWNER TO visitorpass_owner;
REVOKE ALL ON DATABASE :"db_name" FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE :"db_name" TO visitorpass_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO visitorpass_app;
SQL
