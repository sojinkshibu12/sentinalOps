# sentinalOps

**Days 23–25 · Kubernetes** — [Run the Minikube lab, check live telemetry and test rollback](docs/kubernetes.md).

**Day 22 · Docker** — [Build and run the full stack locally, verify images and prepare a GHCR release](docs/docker.md).

**Phase 5 · Web console** — [Start the React dashboard and sign in for live data](frontend/README.md).
An incident intelligence platform for infrastructure metrics. An operator should be able to answer three questions from one incident report.

- Which resource changed, when, and by how much?
- What evidence caused the detector to alert?
- Which safe check should I perform next?

**Phase 4 · Days 15–18** — [Run incident intelligence, dependency analysis and advisory recommendations](docs/intelligence.md).

**Day 14** — [Start the FastAPI inference service](services/anomaly-detection/README.md) to score Kafka telemetry.

**Day 13** — [Evaluate the local model](ml/README.md#day-13-evaluation) and inspect the [recorded results](ml/evaluation/day13.json).

**Phase 3 · Days 11–12** — [Prepare chronological datasets and train Isolation Forest](ml/README.md#chronological-isolation-forest).

**Days 9–10** — [Run the isolated ML lab](ml/README.md) or inspect the [executed anomaly detection notebook](ml/experiments.ipynb).

**Backend and infrastructure** — [Development setup](docs/development.md) and [local infrastructure](docs/infrastructure.md). The [incident service](services/incident-service/README.md) provides PostgreSQL-backed source and incident APIs. Start it with `scripts/run-incidents.sh` after starting Compose. Follow the [Keycloak login guide](docs/authentication.md) to obtain a token.

## Run the infrastructure

With Docker Compose, OpenSSL and Python 3 installed, run from the repository root.

```bash
scripts/infra-up.sh
python3 scripts/check-infra.py
```

Open the [Grafana dashboard](http://127.0.0.1:3000/d/sentinel-infra) as `admin` with the password in `.secrets/grafana`. Check [Prometheus targets](http://127.0.0.1:9090/targets) for scrape health. Run `docker compose down` to stop while keeping data.

## Design walkthrough

1. [Requirements and acceptance targets](docs/requirements.md) define the first demo.
2. [Architecture and database diagrams](docs/architecture.md) trace a sample through three service boundaries and the incident lifecycle.
3. [OpenAPI contract](contracts/openapi.yaml) defines ingestion and operator routes.
4. [Kafka contracts](docs/events.md) link to JSON Schemas and replayable examples.
5. [Architecture decisions](docs/decisions.md) explain the trade-offs for a solo build.

## Live metrics

Compose starts the [Python collector](services/metrics-collector/README.md) with Grafana as the default monitored service. It publishes CPU, memory, request rate, HTTP error ratio, mean latency and missing percentage every 30 seconds. Register Grafana and set `COLLECTOR_SOURCE_UUID` in `.env` to enable CPU incident scoring on a fresh deployment.

## Kafka demo

Register a source and [publish a CPU window twice](docs/events.md) to verify that duplicate events have one effect. The incident service uses a threshold rule and generates a read-only investigation hypothesis. Run `scripts/test-incidents.sh` for isolated integration tests.

## Verify locally

With Python 3.11+ and uv installed, run the following from the repository root.

```sh
uv run --with-requirements contracts/requirements.txt python contracts/check.py
```

The check validates the OpenAPI document, Kafka examples and rejected inputs. The service-level acceptance tests remain implementation work.

## Monitor a custom application

[Connect an HTTP or JSON endpoint, collect live metrics and retrain a per-service model](docs/custom-endpoints.md).

Try the [Fieldwork Coffee demo store](examples/coffee-shop/README.md) to test checkout, HTTP failures, latency and recovery locally.
