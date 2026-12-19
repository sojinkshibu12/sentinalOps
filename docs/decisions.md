# Architecture decision records

All decisions are proposed for the first demo. Review against the [acceptance targets](requirements.md) after the first load and failure tests.

## ADR 001 — Three service boundaries in one repository

**Context.** One engineer needs to demonstrate asynchronous processing and operate the demo locally.

**Decision.** Separate ingestion, detection and incident response. Bundle runbook selection and audit with incident response. Use a single local Compose stack.

**Consequences.** Detection can scale by partition independently. Three processes require tracing and contract tests. A single synchronous application would simplify debugging but couple ingestion availability to detection. Split guidance into another service only if it gains an independent release cycle.

## ADR 002 — PostgreSQL with schema ownership

**Context.** Receipts, evidence and audit entries need transactional updates. The demo has a short raw-data retention period.

**Decision.** Use separate roles and schemas in one instance. Keep identifiers and query fields relational and immutable evidence snapshots in JSONB.

**Consequences.** Local operations stay simple and schema ownership is enforceable. All services share a failure domain. At 100 samples/s one day contains 8.64 million samples. Measure storage and cleanup costs before adding time partitioning or a dedicated time-series store. A separate database per service increases local resource usage.

## ADR 003 — Kafka with transactional outboxes

**Context.** A process may crash between database and broker writes.

**Decision.** Persist outgoing events with state, relay asynchronously and tolerate redelivery as described in [delivery and recovery](events.md).

**Consequences.** Replay and buffering cost extra writes, disk and consumer lag. Direct dual writes could lose events. Polling the telemetry database from detection would bypass the requested Kafka boundary. Increase consumer concurrency up to the partition count when lag grows, then profile relay throughput and hot keys.

## ADR 004 — Deterministic detection and human response

**Context.** The demo lacks labeled incident history and permission to change infrastructure.

**Decision.** Start with a versioned threshold rule and reviewed investigation steps. Preserve raw observations alongside the explanation.

**Consequences.** Operators can reproduce every decision. Fixed thresholds can miss unusual behavior below the threshold or flag normal batch jobs. Evaluate baselines against labeled replays before replacing the rule. Generated commands would require separate review and execution controls.
