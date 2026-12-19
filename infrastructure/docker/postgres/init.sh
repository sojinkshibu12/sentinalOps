#!/bin/sh
set -eu
export MONITOR_PASSWORD="$(cat /run/secrets/monitor)"
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv monitor_password MONITOR_PASSWORD
CREATE ROLE metrics_reader LOGIN PASSWORD :'monitor_password';
GRANT pg_monitor TO metrics_reader;
CREATE SCHEMA telemetry;
CREATE SCHEMA detection;
CREATE SCHEMA incident;
SQL
