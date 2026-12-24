#!/usr/bin/env bash
# Local Compose launcher. The application connects as a schema-scoped login.
set -eo pipefail
cd "$(dirname "$0")/.."
jar=target/incident-service-0.0.1-SNAPSHOT.jar
http_port=${SERVER_PORT:-8080}
if [[ ! $http_port =~ ^[0-9]{1,5}$ ]] || (( 10#$http_port > 65535 )); then
    echo "Invalid SERVER_PORT: $http_port" >&2
    exit 1
fi

# Avoid rebuilding the jar underneath a live instance of this checkout.
if (( 10#$http_port != 0 )) && (echo -n >"/dev/tcp/127.0.0.1/$http_port") 2>/dev/null; then
    url="http://127.0.0.1:$http_port"
    pid=$(ss -H -ltnp "sport = :$http_port" | sed -n 's/.*pid=\([0-9]*\),.*/\1/p' | head -1)
    if [[ -n $pid && $(readlink "/proc/$pid/cwd") == "$PWD/services/incident-service" ]] &&
        grep -Fxqz -- "$jar" "/proc/$pid/cmdline" &&
        curl -fsS --max-time 5 "$url/actuator/health" | grep -q '"status":"UP"'; then
        echo "Incident service already healthy at $url (PID $pid). No rebuild or restart performed."
        echo "To apply code changes, stop that instance and rerun this script."
        exit 0
    fi
    echo "Port $http_port is occupied. Check the listener with: ss -ltnp 'sport = :$http_port'" >&2
    exit 1
fi

source scripts/activate.sh
set -u
umask 077
mkdir -p .secrets
chmod 700 .secrets
if [[ ! -f .secrets/incident-db ]]; then openssl rand -hex 32 > .secrets/incident-db; fi
export INCIDENT_DB_PASSWORD="$(cat .secrets/incident-db)"
export KEYCLOAK_URL="http://$(docker compose port keycloak 8080)"
curl -fsS "$KEYCLOAK_URL/realms/sentinelops/.well-known/openid-configuration" >/dev/null
export KAFKA_BOOTSTRAP_SERVERS="$(docker compose port kafka 9092)"
port=$(docker compose port postgres 5432)
export INCIDENT_DB_URL="jdbc:postgresql://$port/sentinelops?currentSchema=incident"
docker compose exec -T -e INCIDENT_DB_PASSWORD postgres psql -v ON_ERROR_STOP=1 -U postgres -d sentinelops <<'SQL'
\getenv password INCIDENT_DB_PASSWORD
SELECT 'CREATE ROLE incident_app LOGIN PASSWORD ' || quote_literal(:'password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'incident_app') \gexec
GRANT USAGE, CREATE ON SCHEMA incident TO incident_app;
SQL
cd services/incident-service
mvn -B -ntp package
# An explicit origin list stays restrictive unless public HTTPS is opted in.
if [[ -v MONITOR_ORIGINS ]]; then public_default=false; else public_default=true; fi
export MONITOR_PUBLIC_HTTPS="${MONITOR_PUBLIC_HTTPS:-$public_default}"
export MONITOR_ORIGINS="${MONITOR_ORIGINS-http://127.0.0.1:8080,http://127.0.0.1:8000,http://127.0.0.1:8001,http://127.0.0.1:3105}"
python -c "import psycopg, psutil, sklearn, httpx, aiokafka" || { echo "Install services/metrics-collector/requirements-endpoints.txt in .venv"; exit 1; }
INCIDENT_DB_ADDRESS="$port" OPENBLAS_NUM_THREADS=1 python ../metrics-collector/endpoints.py "$$" &
exec java -jar "$jar" --spring.flyway.locations=classpath:db/migration,classpath:db/local
