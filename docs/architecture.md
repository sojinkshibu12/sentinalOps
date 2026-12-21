# Architecture

## High-level design

```mermaid
flowchart LR
    G[Grafana process and HTTP metrics] --> M[Prometheus]
    M --> T[Python collector]
    T --> K{{telemetry.metrics.v1}}
    T --> W{{telemetry.window.v1}}
    W --> S[CPU scorer]
    S --> O[(PostgreSQL outbox)]
    O --> R[Relay]
    R --> A{{ai.score.v1}}
    A --> I[Incident worker and API]
    U[Authenticated operator] --> I
    I --> O
    R --> C{{incident.changed.v1}}
    C --> H[Opening-event analysis]
    H --> O
    R --> F{{rca.result.v1}}
    F --> I
    R --> P{{source.created.v1}}
```

The [Kafka pipeline](events.md) runs scoring, incident processing and hypothesis generation as separate consumer groups in one deployment. Only opening events produce an RCA result. Each consumer can quarantine records in `incident.dlq`. The following boundaries describe the target service split and earlier raw-sample design.

| Bounded context | Owns | Boundary |
|---|---|---|
| Telemetry ingestion | Sample validation, deduplication, durable receipts and publication | Knows nothing about alert thresholds. |
| Detection | Rolling windows, rule revisions and finding publication | Produces evidence independently of operator workflow. |
| Incident response | Correlation, incident state, runbook snapshots and audit trail | Never queries live telemetry to reconstruct old evidence. |

## Database ER diagram

```mermaid
erDiagram
    SAMPLE ||--o| INGEST_OUTBOX : queues
    DETECTOR_STATE ||--o{ FINDING_OUTBOX : emits
    TENANTS ||--o{ SOURCES : registers
    SOURCES ||--o{ INCIDENTS : reports
    INCIDENTS ||--o{ INCIDENT_EVIDENCE : contains
    INCIDENTS |o--o{ AUDIT_LOGS : records
    SOURCES |o--o{ AUDIT_LOGS : records
    TENANTS ||--o{ OUTBOX_EVENTS : queues
    TENANTS ||--o{ PROCESSED_EVENTS : deduplicates
    SAMPLE {
        uuid sample_id PK
        string resource_id
        string metric
        decimal value
        timestamp observed_at
        timestamp accepted_at
    }
    INGEST_OUTBOX {
        uuid event_id PK
        uuid sample_id FK,UK
        json payload
        timestamp published_at
    }
    DETECTOR_STATE {
        string stream_key PK
        timestamp last_observed_at
        json window
        boolean firing
    }
    FINDING_OUTBOX {
        uuid event_id PK
        string stream_key FK
        json payload
        timestamp published_at
    }
    TENANTS {
        uuid id PK
        string name
    }
    SOURCES {
        uuid id PK
        uuid tenant_id FK
        string name
        string resource_id
        timestamp created_at
    }
    INCIDENTS {
        uuid id PK
        uuid tenant_id FK
        uuid source_id FK
        string rule_id
        string severity
        string status
        int version
        timestamp opened_at
        timestamp acknowledged_at
        timestamp resolved_at
        string explanation
        json guidance
    }
    INCIDENT_EVIDENCE {
        uuid tenant_id PK,FK
        uuid finding_id PK
        uuid incident_id FK
        json finding
        timestamp recorded_at
    }
    AUDIT_LOGS {
        bigint id PK
        uuid tenant_id FK
        uuid incident_id FK
        uuid source_id FK
        int version
        string actor
        string action
        string note
        timestamp recorded_at
    }
    OUTBOX_EVENTS {
        uuid event_id PK
        bigint sequence_id UK
        uuid tenant_id FK
        uuid aggregate_id
        string event_type
        json payload
        timestamp created_at
        timestamp published_at
    }
    PROCESSED_EVENTS {
        uuid tenant_id PK,FK
        string consumer PK
        uuid event_id PK
        timestamp processed_at
    }
```

Use UTC timestamps with time zone. Index samples by acceptance time for expiry, pending outbox rows by insertion sequence and incidents by descending opening time and ID. Add a unique partial index on `(tenant_id, source_id, rule_id) WHERE status <> 'RESOLVED'`. The audit key orders every change within an incident. Grant the API insert and select access only on audit entries. A separate retention job removes expired records. Keep pending outbox rows and their source records until delivered.

## Target raw-sample processing rules

1. Ingestion compares normalized payloads on sample ID collisions within the 24-hour retention period. Insert the sample and outbox row atomically. Return 202 after commit. Reject timestamps older than 24 hours or over 60 seconds ahead of server time for new IDs.
2. Detection locks state per resource and metric. Ignore timestamps at or below the watermark and count them. For a new timestamp, advance the watermark. A gap outside 45–75 seconds resets the streak before evaluating the current reading. A value below 90 clears the window and firing flag. Otherwise retain the latest three qualifying samples. On first reaching three, set firing and enqueue a finding in the same transaction. Stay silent until the streak resets. Resolution alone does not reset the detector.
3. The incident consumer ignores previously stored finding IDs. Serialize writes per resource and rule, then create an OPEN incident or append to the active one. Store evidence, increment version and append an audit row in one transaction. On duplicate evidence roll back the entire change. The first version is 1. Correlation uses processing order, so a delayed finding can open a new incident after resolution. Show observation and opening times separately.
4. Responders supply the displayed version. Validate the state transition and condition the SQL update on the tenant, incident ID and expected version. Save the updated row, audit entry and outbox event atomically. A conflict requires reloading the report. Readers have no write access.

```mermaid
stateDiagram-v2
    [*] --> OPEN : first finding
    OPEN --> ACKNOWLEDGED : acknowledge
    ACKNOWLEDGED --> RESOLVED : resolve with note
    RESOLVED --> [*]
```

## Example report

**checkout-01 · HIGH · OPEN** — CPU reached 92%, 94% and 96% at 10:00, 10:01 and 10:02 UTC on 19 December 2026. All three readings met the 90% threshold for `cpu-high` revision 1. The cause is unknown.

Snapshot `cpu-investigation` revision 1 when opening the incident.

1. Compare CPU with traffic and request latency over the same interval.
2. Inspect per-process utilization and recent deployments using read-only dashboards.
3. If latency is rising or the cause remains unclear, escalate to the service owner with the observation window and sample IDs.

Before resolving, check current CPU and latency and record the outcome. The operator owns this judgment. The API requires a note and does not verify recovery automatically.
