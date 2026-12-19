# sentinalOps

An incident intelligence platform for infrastructure metrics. An operator should be able to answer three questions from one incident report.

- Which resource changed, when, and by how much?
- What evidence caused the detector to alert?
- Which safe check should I perform next?

**Phase 1 · Day 6** — [Development setup](docs/development.md) and [local infrastructure](docs/infrastructure.md). The [incident service](services/incident-service/README.md) provides PostgreSQL-backed source and incident APIs. Start it with `scripts/run-incidents.sh` after starting Compose. Follow the [Keycloak login guide](docs/authentication.md) to obtain a token.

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

## Planned end-to-end demo

Send CPU readings of 92, 94 and 96 percent for `checkout-01` at one-minute intervals. The third reading opens a high CPU incident. Inspect the readings, threshold and suggested checks. Replay the last sample and verify that the incident count stays at one. Acknowledge, investigate and record a resolution.

## Verify locally

With Python 3.11+ and uv installed, run the following from the repository root.

```sh
uv run --with-requirements contracts/requirements.txt python contracts/check.py
```

The check validates the OpenAPI document, Kafka examples and rejected inputs. The service-level acceptance tests remain implementation work.
