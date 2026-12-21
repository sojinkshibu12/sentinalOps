# Kafka integration

The [Python collector](../services/metrics-collector/README.md) samples Prometheus every 30 seconds. The incident-service JVM hosts four independent Spring Kafka listener groups and a PostgreSQL outbox relay. Each topic has three partitions and one replica on the local KRaft broker. The local pipeline uses a deterministic CPU rule and a templated hypothesis. No trained model or automated remediation is involved.

## Try a duplicate delivery

1. Start `scripts/infra-up.sh` and `scripts/run-incidents.sh`. In another terminal, [register a source](../services/incident-service/README.md) as Admin or use an existing source's UUID. Choose a test source because this writes a real incident to the local database.
2. Run `scripts/publish-window.py <source-uuid> --duplicate`. This development tool uses local Compose access to look up the tenant and resource and sends identical records with the same event ID. A new invocation creates a new event ID.
3. Sign in as Engineer or Viewer using the [login guide](authentication.md). Fetch `GET /api/v1/incidents?resourceId=checkout-01` with the actual resource ID. Inspect `GET /api/v1/incidents/{id}`. For a fresh source expect one OPEN incident with one finding followed by one hypothesis. The asynchronous hypothesis increments the incident version, so reload before acknowledging.
4. Inspect the published chain using the trace ID printed by the tool.

```bash
docker compose exec postgres psql -U postgres -d sentinelops
```

```sql
SELECT sequence_id, event_type, attempts, published_at
FROM incident.outbox_events
WHERE trace_id = '<trace-uuid>'
ORDER BY sequence_id;
```

## Topics and groups

| Topic | Producer | Consumer group | Aggregate ID and payload |
|---|---|---|---|
| telemetry.metrics.v1 | Python collector | Available for analytics | [Flat metrics snapshot](../contracts/metrics.json) |
| telemetry.window.v1 | Python collector or local window publisher | window-scoring-v1 | Source UUID and [three readings](../contracts/window.json) |
| ai.score.v1 | Window scorer | incident-scoring-v1 | Source UUID, original window under `window` and integer `score` |
| incident.changed.v1 | Incident transactions | rca-analysis-v1 | Incident UUID and versioned [Incident snapshot](../contracts/openapi.yaml) |
| rca.result.v1 | Opening-event analysis | incident-rca-v1 | Incident UUID, positive `basisVersion` and `hypothesis` |
| incident.dlq | Failed consumers | Manual review | Original key and bytes with failure headers |
| source.created.v1 | Existing source API outbox | Reserved for collectors | Source UUID and source snapshot |

The earlier `metrics.v1`, `findings.v1` and corresponding `.dlq` topics remain provisioned for compatibility with the [metric](../contracts/metric.json) and [finding](../contracts/finding.json) designs. Day 7 starts at the window boundary.

## Wire format and behavior

Raw snapshots follow their own [snake_case contract](../contracts/examples/metrics.json). Other events use the window envelope described here. Use a UTF-8 key of `tenantId:aggregateId` and a UTF-8 UUID header named `traceId`. The [example window](../contracts/examples/window.json) shows the JSON envelope. Set `eventId` once per logical event. The other fields are `tenantId`, `aggregateId`, `type`, `occurredAt` in UTC, and an object `payload`. The event type equals the topic except on `incident.changed.v1`, where the following types identify each change.

- `incident.opened.v1` triggers a single RCA hypothesis.
- `incident.evidence-added.v1` records a new qualifying window on an existing active incident.
- `incident.rca-added.v1` records a hypothesis without triggering another analysis.
- `incident.acknowledged.v1` and `incident.resolved.v1` reflect API updates.

A window must contain three distinct CPU samples from the same registered resource in ascending order, each 45–75 seconds apart. Score 1 requires all three values to reach 90%. Score 0 records the consumption without opening an incident. Every distinct qualifying window contributes evidence. Only one unresolved incident per tenant, source and rule is allowed. An arriving hypothesis never changes the incident's status.

## Failure and replay

- The producer uses idempotent sends and waits for all in-sync replicas. A single local replica cannot tolerate broker disk loss. The local broker uses plaintext and trusts local writers. Before exposing it, configure authenticated connections, producer ACLs and tenant-specific write boundaries.
- Each consumer commits a deduplication key `(tenant_id, consumer, event_id)`, its business writes and new outbox rows in one database transaction. Spring commits the Kafka offset after successful processing. A duplicate returns without repeating business writes.
- The relay locks one eligible row at a time and marks it published after broker acknowledgement. Failed sends back off from one to 30 seconds. Earlier pending rows block later rows for that aggregate only. A crash after sending can publish the same event twice. Downstream consumers must deduplicate by stable ID.
- Invalid JSON or an invalid key goes directly to `incident.dlq`. Other record failures get two retries one second apart. Database connection failures retry every five seconds. If DLQ publication fails, the record remains pending. Inspect `sourceTopic`, `sourcePartition`, `sourceOffset`, `failure` and the original trace header if present. Correct the cause and republish to the original topic using the same identity, key and trace. Never replay blindly.
- Broker retention is 24 hours. There is no automatic pruning of the processed-event or outbox tables yet. Protect these records for at least the full replay horizon.
