# Kafka contracts

Use UTF-8 JSON values, UTC RFC 3339 timestamps and a required `traceId` UUID header propagated from ingestion to the finding triggered by that sample. Partition both topics by the exact UTF-8 resource ID. Use one consumer group per downstream context.

| Topic | Producer → consumer group | Value schema | Example |
|---|---|---|---|
| metrics.v1 | Ingestion → detection-v1 | [Metric](../contracts/metric.json) | [Third CPU sample](../contracts/examples/metric.json) |
| findings.v1 | Detection → incidents-v1 | [Finding](../contracts/finding.json) | [Threshold breach](../contracts/examples/finding.json) |

The metric event ID is the client sample ID. The finding event ID is a UUID generated once when the outbox row is inserted. Embedded readings carry the original IDs. Require three distinct IDs in chronological order with the same resource, metric and qualifying cadence. Validate these relationships in application code. The detector uses observation time for the streak and publication order for late-data handling.

## Delivery and recovery

- Begin with three partitions per topic and one relay per producing service. Add an increasing database sequence to both outboxes. Publish committed rows in sequence per key and wait for broker acknowledgement before marking published. A crash in between can duplicate a record. Single-node Kafka uses replication factor one for development.
- Commit consumer offsets only after local commit. Process a partition serially. Retry transient failures with backoff capped at 30 seconds. Pause affected partitions while dependencies are down. Return 503 if ingestion cannot persist. A broker outage alone leaves accepted rows pending.
- For malformed records, publish the original bytes to the source topic suffixed with `.dlq` with headers for source partition, offset and failure code. Commit only after acknowledgement. Restrict access to maintainers, retain for 24 hours and alert. Investigate missing readings before replay since the watermark may already have advanced.
- Retain detector watermarks beyond the replay horizon. Replay within 24 hours uses the original keys and IDs. Rebuild older history in isolation to avoid opening live incidents. Purge published rows after 24 hours.
- The contracts reject unknown fields. Changes to the payload shape require a new topic major version. Deploy compatible consumers before switching producers. Keep the same IDs during migration and drain old partitions before cutover.
