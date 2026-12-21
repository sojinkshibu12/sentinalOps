# Metrics collector

The Python 3.12 collector queries Prometheus at startup and every 30 seconds. Each instance monitors one job. The local default is the running Grafana process, whose metrics are already scraped every 15 seconds. Grafana's built-in health and scrape traffic contributes to the reported request rate.

## Start and inspect

From the repository root, run `scripts/infra-up.sh`. Docker Compose builds the collector and starts it after Prometheus and Kafka topic initialization. The collector requires no inbound port. Rebuild after Python changes using `docker compose up -d --build --no-deps metrics-collector`.

```bash
docker compose logs -f metrics-collector
docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server kafka:29092 --topic telemetry.metrics.v1 --from-beginning --max-messages 3
```

The [snapshot](../../contracts/examples/metrics.json) uses a human-readable resource name in `source_id`. The [JSON schema](../../contracts/metrics.json) also defines the event UUID, UTC observation time and tenant UUID. Unavailable measurements are JSON null. A measured zero remains zero.

| Field | Calculation |
|---|---|
| cpu | Two-minute rate of process CPU seconds divided by allocated cores, capped at 1 |
| memory | Resident process bytes divided by the memory budget, capped at 1 |
| requests_per_second | Sum of two-minute HTTP request counter rates |
| error_rate | HTTP 5xx rate divided by the rate of requests carrying an HTTP status |
| latency_ms | Total duration rate divided by request rate, converted from seconds to milliseconds |
| missing_metric_percentage | Number of missing signals divided by five, multiplied by 100 |

No requests means zero request rate and undefined latency and error ratio. Missing series, nonfinite results and failed queries count as missing. If a scrape target for the job is down, the collector reports the job's metrics as missing to avoid presenting incomplete totals as a healthy service.

## Connect an installation to incident scoring

1. Run `scripts/run-incidents.sh`. Sign in as [Admin](../../docs/authentication.md) and register a [source](../incident-service/README.md) using `{"name":"Grafana","resourceId":"grafana"}`. If already registered, get the existing `sourceId` from `GET /api/v1/sources`.
2. Set `COLLECTOR_SOURCE_UUID` in the root `.env` to that UUID. The configured tenant must own the source. The configured resource name must match its `resourceId`.
3. Run `docker compose up -d --no-deps metrics-collector`. Look for `Delivered telemetry.window.v1` after two minutes of uninterrupted CPU readings.
4. Follow the [trace instructions](../../docs/events.md) to check the score. A normal score of 0 produces no incident.

With no UUID, the collector still publishes snapshots keyed by tenant and resource name. With a UUID, the key is `tenantId:sourceId` using the registered UUID. The collector also sends rolling CPU windows with three one-minute-spaced readings converted to percentages. A missing required reading suppresses the window. The snapshot and corresponding window share a trace ID and the last reading uses the snapshot's event ID.

For another service, set the remaining `COLLECTOR_*` variables in [the environment template](../../.env.example). The job must expose `process_cpu_seconds_total`, `process_resident_memory_bytes` and an HTTP duration metric in seconds with `_sum` and `_count` series. Use a job dedicated to the configured tenant and set aggregate CPU and memory budgets for all instances.

## Reliability and tests

SQLite in the `collector-data` volume preserves recently observed CPU readings and pending Kafka messages. A single relay sends in order, waits for acknowledgement and reconnects with backoff. A crash between acknowledgement and deletion can repeat the original event ID. Consumers should deduplicate. The queue uses local disk and has no automatic expiry. Monitor disk space during prolonged outages. Container health checks recent database activity, while delivery logs confirm broker acknowledgements.

```bash
source scripts/activate.sh
cd services/metrics-collector
python -m pip install -r requirements-dev.txt
python -m pytest -q --cov=collector --cov-fail-under=90
mypy --strict collector.py test_collector.py
ruff check .
black --check collector.py
black --check test_collector.py
```
