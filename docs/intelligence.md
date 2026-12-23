# Incident intelligence

The local AI profile feeds the [incident API](../services/incident-service/README.md). The detector is experimental. Its half-second training windows differ from the collector's 30-second observations. Treat an incident as a request to investigate. No component executes remediation.

## Run the local pipeline

From the repository root, [train the local model](../ml/README.md#chronological-isolation-forest) on a new checkout. Install the RCA Python dependencies in the project virtual environment for integration tests.

```bash
COMPOSE_PROFILES=ai ./scripts/infra-up.sh
docker compose up -d --build --wait anomaly-detection rca-service
./scripts/run-incidents.sh
```

The launcher applies Flyway V3 and runs Spring Boot in the foreground. Stop an existing Java instance before rebuilding. Register the collector's resource ID in its tenant using an Admin account. The default is `grafana`. Use the lowercase resource names in the graph below for multi-service experiments. Configure one collector per source or supply matching [snapshots](../contracts/metrics.json) to Kafka. The default installation has only one collector.

```mermaid
flowchart LR
  A[Collector] -->|telemetry.metrics.v1| B[Local detector]
  B -->|ai.prediction.v1| C[Spring Boot]
  C -->|windows, evidence, history, outbox| D[(PostgreSQL)]
  D -->|outbox relay| E[incident.changed.v1]
  E --> F[Opening event consumer]
  F -->|tenant-scoped observations| G[Python RCA]
  G --> F
  F -->|outbox| H[rca.result.v1]
  H --> C
```

Use `PREDICTION_MODE=shadow docker compose up -d --no-deps anomaly-detection` to suspend new ML-driven incidents. Use `active` to resume. Only Kafka predictions are eligible. HTTP `POST /predict` never opens incidents. The existing deterministic three-reading CPU rule runs independently.

## Persistence and severity

The Spring consumer uses the tenant and registered source, verifies the Kafka key, and locks that source before accepting a window. Use the original collector key and a UUID `traceId` header. Shadow events and missing-data warnings do not count. The detector flags missing data when at least half the five metrics are absent. Duplicate IDs, equal timestamps and out-of-order snapshots cannot advance the window. The database retains accepted predictions across restarts.

After three valid observations, two or three anomalies open an incident. The three snapshots, severity, recommendations, audit entry and outbox event commit together. Active CPU and prediction incidents suppress duplicate openings for the same source. Acknowledging keeps the incident active. After resolution a new prediction incident needs three fresh observations. The highest observed impact among the anomalous windows sets opening severity.

| Severity | Opening evidence |
|---|---|
| CRITICAL | At least 50% HTTP errors |
| HIGH | At least 5% errors, latency at least 1,000 ms, or pod restarts |
| MEDIUM | Another recognized problem such as CPU or memory pressure |
| LOW | Model anomaly without a matched symptom |

## Evidence and advice

On opening, the prediction handler's downstream consumer sends the earliest anomalous timestamp and score per tenant source from the preceding five minutes, ending at the triggering observation. The [RCA service](../services/rca-service/README.md) ranks observed dependencies. A ranking is a timing hypothesis. Missing observations or a single monitored service limit how much it can explain. The original CPU path retains its CPU hypothesis.

The [knowledge base](../services/incident-service/src/main/resources/db/migration/V3__incident_intelligence.sql) stores revisioned investigation text. CPU and memory rules use 85%, error rate uses 5%, and latency uses 500 ms. The optional snapshot fields `database_latency_ms`, `kafka_consumer_lag` and `pod_restarts` enable database, lag and restart recommendations. Their thresholds are 500 ms, 1,000 messages and one restart. The default collector does not emit these optional fields. The PostgreSQL resource can also use its own measured latency. Unknown symptoms receive a baseline comparison recommendation.

Sign in as an Engineer using the [Keycloak guide](authentication.md). Read the incident and use its current version and an attached problem ID when sending feedback.

```bash
token=$(scripts/incident-token.py)
api=http://127.0.0.1:8080/api/v1
curl -fsS -H "Authorization: Bearer $token" "$api/incidents?status=OPEN"
# Set id to a returned incident UUID.
curl -fsS -H "Authorization: Bearer $token" "$api/incidents/$id"
# Example for an incident at version 2 with high-memory guidance.
curl -fsS -H "Authorization: Bearer $token" -H 'Content-Type: application/json' \
  -d '{"expectedVersion":2,"problem":"high-memory","helpful":true,"note":"Heap growth confirmed"}' \
  "$api/incidents/$id/feedback"
```

Look for `evidence[].ranking`, `guidance.recommendations` and `history`. Feedback appends a vote and actor to the versioned history. A vote never grants approval. The operator must review and approve any action outside the service. Refresh after feedback or RCA updates before acknowledging and resolving. The only status transitions are OPEN → ACKNOWLEDGED → RESOLVED.

## Failure handling

- The detector limits polls to ten records, processes sequentially and commits only after delivery. Model calls have a two-second deadline. Three failures open a 30-second circuit. Static checks produce `rules-v1` scores while the model is unavailable. A missing model at startup requires a restart after restoration. This fallback needs the Python worker running.
- Malformed telemetry goes to `ai.prediction.dlq`. Kafka reconnection retries grow to 30 seconds. Spring polls up to 20 records and retries transient record failures after one and two seconds before `incident.dlq`. Database outages use a separate persistent retry policy. The outbox defers failed messages with exponential backoff.
- The RCA client has a 400 ms connect timeout and one-second request deadline. Three failed calls open its circuit for 30 seconds. The incident keeps its evidence and receives an explicit analysis-unavailable message. The Python endpoint accepts 30 requests per second per worker and limits concurrency to 40.
- Stop Java with Ctrl+C, then use `docker compose --profile ai down`. Spring allows 30 seconds per shutdown phase. Python closes Kafka clients on shutdown. Replayed events are deduplicated. The local prediction table has no automated retention yet.

## Verify

```bash
.venv/bin/python -m pytest -q services/anomaly-detection services/rca-service ml
.venv/bin/python contracts/check.py
./scripts/test-incidents.sh
```

The last command uses local Keycloak and starts isolated Kafka, PostgreSQL and RCA instances. It exercises duplicate deliveries, dependency ordering, access control, optimistic locking and history.
