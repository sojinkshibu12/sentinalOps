#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")/.."
source scripts/activate.sh
set -u
export INCIDENT_DB_PASSWORD="$(openssl rand -hex 32)"
KEYCLOAK_URL="http://$(docker compose port keycloak 8080)"
INCIDENT_TOKENS=$(mktemp -d)
export KEYCLOAK_URL INCIDENT_TOKENS
rca_pid=""
cleanup() {
    if [[ -n $rca_pid ]]; then kill "$rca_pid" 2>/dev/null || true; fi
    rm -f "$INCIDENT_TOKENS"/sentinelops-*
    rmdir "$INCIDENT_TOKENS"
    if [[ -n $broker ]]; then docker stop "$broker" >/dev/null; fi
    if [[ -n ${id:-} ]]; then docker stop "$id" >/dev/null; fi
}
id=""
broker=""
trap cleanup EXIT
# Tests must never consume the developer's topics or publish disposable database rows there.
kafka_port=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
export KAFKA_BOOTSTRAP_SERVERS="127.0.0.1:$kafka_port"
broker=$(docker run --rm -d -p "127.0.0.1:$kafka_port:9092" \
    -e KAFKA_NODE_ID=1 -e KAFKA_PROCESS_ROLES=broker,controller \
    -e KAFKA_LISTENERS=PLAINTEXT://:9092,CONTROLLER://:9093 \
    -e "KAFKA_ADVERTISED_LISTENERS=PLAINTEXT://$KAFKA_BOOTSTRAP_SERVERS" \
    -e KAFKA_CONTROLLER_LISTENER_NAMES=CONTROLLER -e KAFKA_CONTROLLER_QUORUM_VOTERS=1@localhost:9093 \
    -e KAFKA_LISTENER_SECURITY_PROTOCOL_MAP=PLAINTEXT:PLAINTEXT,CONTROLLER:PLAINTEXT \
    -e KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR=1 -e KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS=0 \
    -e KAFKA_AUTO_CREATE_TOPICS_ENABLE=false -e 'KAFKA_HEAP_OPTS=-Xms128m -Xmx384m' apache/kafka:4.1.1)
rca_port=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
export RCA_URL="http://127.0.0.1:$rca_port"
python3 -m uvicorn analysis_api:app --app-dir services/rca-service --host 127.0.0.1 --port "$rca_port" &
rca_pid=$!
curl --retry 8 --retry-delay 1 --retry-connrefused -fsS "$RCA_URL/health" >/dev/null
python3 scripts/test-login.py "$INCIDENT_TOKENS"
export MONITOR_ORIGINS=http://127.0.0.1:8000
export MONITOR_PUBLIC_HTTPS=true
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
mvn -B -ntp "${INCIDENT_TEST_PHASE:-verify}"
