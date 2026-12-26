#!/bin/sh
# Works for an empty cluster and existing development volumes.
set -eu
export PGPASSWORD="$(cat /run/secrets/postgres)"
export APP_PASSWORD="$(cat /run/secrets/incident-db)"
psql -X -v ON_ERROR_STOP=1 -h postgres -U postgres -d sentinelops <<'SQL'
\getenv app_password APP_PASSWORD
SELECT 'CREATE ROLE incident_app LOGIN PASSWORD ' || quote_literal(:'app_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'incident_app') \gexec
GRANT USAGE, CREATE ON SCHEMA incident TO incident_app;
SQL
PGPASSWORD="$APP_PASSWORD" psql -X -h postgres -U incident_app -d sentinelops -c 'SELECT 1'
