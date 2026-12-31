#!/bin/sh
# Creates the two database roles. Runs once, when the Postgres volume is first initialised.
#   zovapex_owner  owns the schema; used only by migrations
#   zovapex_app    used by the API and workers; owns nothing, so row level security applies
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v owner_password="$ZOVAPEX_OWNER_PASSWORD" -v app_password="$ZOVAPEX_APP_PASSWORD" <<'SQL'
CREATE ROLE zovapex_owner LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :'owner_password';
CREATE ROLE zovapex_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
CREATE DATABASE zovapex OWNER zovapex_owner;
REVOKE ALL ON DATABASE zovapex FROM PUBLIC;
GRANT CONNECT ON DATABASE zovapex TO zovapex_app;
SQL
