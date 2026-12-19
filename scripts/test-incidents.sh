#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")/.."
source scripts/activate.sh
set -u
export INCIDENT_DB_PASSWORD="$(openssl rand -hex 32)"
KEYCLOAK_URL="http://$(docker compose port keycloak 8080)"
INCIDENT_TOKENS=$(mktemp -d)
export KEYCLOAK_URL INCIDENT_TOKENS
cleanup() {
    rm -f "$INCIDENT_TOKENS"/sentinelops-*
    rmdir "$INCIDENT_TOKENS"
    if [[ -n ${id:-} ]]; then docker stop "$id" >/dev/null; fi
}
id=""
trap cleanup EXIT
python3 scripts/test-login.py "$INCIDENT_TOKENS"
export INCIDENT_DB_USER=postgres INCIDENT_INTEGRATION=true
export POSTGRES_PASSWORD="$INCIDENT_DB_PASSWORD"
id=$(docker run --rm -d -e POSTGRES_PASSWORD -p 127.0.0.1::5432 postgres:17-alpine)
export INCIDENT_DB_URL="jdbc:postgresql://$(docker port "$id" 5432/tcp)/postgres?currentSchema=incident"
for attempt in {1..60}; do
    if docker exec "$id" pg_isready -h 127.0.0.1 -U postgres >/dev/null; then break; fi
    sleep 1
done
docker exec "$id" psql -U postgres -v ON_ERROR_STOP=1 -c 'CREATE SCHEMA incident'
cd services/incident-service
mvn -B -ntp verify
