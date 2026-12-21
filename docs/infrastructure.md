# Day 3 · Local infrastructure

Run `scripts/infra-up.sh` from a Bash shell with Docker Compose, OpenSSL and Docker daemon access. The first run downloads the images, copies [.env.example](../.env.example) to `.env` if missing and creates random passwords in a private `.secrets/` directory. Later runs reuse those files. Keep them with the local data. Replacing the files alone does not rotate existing database or Grafana passwords.

## Network and discovery

Compose creates a bridge network for the project. Each service name resolves to a container address on that network. A container's localhost reaches itself. For example, Grafana queries `http://prometheus:9090`. The browser connects to Grafana through the published host port.

| Component | Host endpoint | Compose endpoint | Named volume |
|---|---|---|---|
| PostgreSQL | 127.0.0.1:15432 | postgres:5432 | postgres-data |
| [Keycloak](authentication.md) | http://127.0.0.1:8180 | keycloak:8080 | keycloak-data |
| Kafka | 127.0.0.1:9092 | kafka:29092 | kafka-data |
| Prometheus | [Targets](http://127.0.0.1:9090/targets) | prometheus:9090 | prometheus-data |
| Grafana | [Dashboard](http://127.0.0.1:3000/d/sentinel-infra) | grafana:3000 | grafana-data |
| PostgreSQL exporter | Internal only | postgres-exporter:9187 | Stateless |
| [Metrics collector](../services/metrics-collector/README.md) | No inbound port | Outbound Prometheus and Kafka connections | collector-data |
| Kafka exporter | Internal only | kafka-exporter:9308 | Stateless |

Change published ports in `.env` and rerun the startup script if necessary. Kafka advertises separate host and internal addresses so clients can reconnect using the metadata returned by the broker. Port 9093 serves only the KRaft controller on the Compose network. This single-node broker uses plaintext and replication factor one. Use it only on a trusted local machine.

## Inspect the stack

```bash
docker compose ps -a
python3 scripts/check-infra.py
docker compose exec postgres psql -U postgres -d sentinelops -c '\dn'
docker compose exec kafka /opt/kafka/bin/kafka-metadata-quorum.sh --bootstrap-server kafka:29092 describe --status
docker compose exec prometheus promtool check config /etc/prometheus/prometheus.yml
```

- PostgreSQL creates `telemetry`, `detection` and `incident` schemas on first initialization. The database is `sentinelops`. For local administration use `postgres` with the password in `.secrets/postgres`. The exporter has its own `metrics_reader` login with `pg_monitor`. Create separate application roles and migrations when implementing services.
- The one-shot `kafka-init` container should exit with code 0. It creates the [Day 7 pipeline topics](events.md) alongside the original metrics and findings topics and their dead-letter topics with three partitions each. Automatic topic creation is disabled. Log retention is 24 hours with segment-based cleanup.
- Prometheus scrapes four targets every 15 seconds. Local retention is bounded by seven days or 1 GB of blocks. The exporters query PostgreSQL and Kafka directly.
- Sign in to Grafana as `admin` with the password from `cat .secrets/grafana`. The provisioned dashboard shows database availability, broker count, healthy scrape targets, connections, topic offsets and scrape durations. Offsets can stay at zero until producers start.

## Storage and recovery

`docker compose stop` pauses operation by stopping containers. Run `scripts/infra-up.sh` to resume. `docker compose down` removes the containers and network and retains all six named volumes. Avoid `down -v` unless you intend to destroy the stored data. Volumes survive container replacement but do not protect against disk loss.

If startup fails, inspect `docker compose ps -a` and `docker compose logs --tail=60 SERVICE` with the affected service name. Check port conflicts and Docker memory first. PostgreSQL initialization runs only on an empty data directory. Apply schema changes to existing databases via migrations. After changing provisioned monitoring files, restart the affected service with `docker compose restart prometheus grafana` and rerun the check.
