# sentinalOps

An incident intelligence platform for infrastructure metrics. An operator should be able to answer three questions from one incident report.

- Which resource changed, when, and by how much?
- What evidence caused the detector to alert?
- Which safe check should I perform next?

**Phase 1 · Day 1** — Proposed design and interface contracts. No running services yet.

## Design walkthrough

1. [Requirements and acceptance targets](docs/requirements.md) define the first demo.
2. [Architecture and database diagrams](docs/architecture.md) trace a sample through three service boundaries and the incident lifecycle.
3. [OpenAPI contract](contracts/openapi.yaml) defines ingestion and operator routes.
4. [Kafka contracts](docs/events.md) link to JSON Schemas and replayable examples.
5. [Architecture decisions](docs/decisions.md) explain the trade-offs for a solo build.

## First demo

Send CPU readings of 92, 94 and 96 percent for `checkout-01` at one-minute intervals. The third reading opens a high CPU incident. Inspect the readings, threshold and suggested checks. Replay the last sample and verify that the incident count stays at one. Acknowledge, investigate and record a resolution.

## Verify locally

With Python 3.11+ and uv installed, run the following from the repository root.

```sh
uv run --with-requirements contracts/requirements.txt python contracts/check.py
```

The check validates the OpenAPI document, Kafka examples and rejected inputs. The service-level acceptance tests remain implementation work. GitHub publication is deferred.
