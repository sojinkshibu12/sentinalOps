package io.sentinelops.incident.infrastructure.kafka;

import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.ObjectMapper;

@Component
public class OutboxRelay {
    private static final Logger LOG = LoggerFactory.getLogger(OutboxRelay.class);
    private final JdbcClient db;
    private final TransactionTemplate transactions;
    private final BrokerPublisher publisher;
    private final ObjectMapper json;

    public OutboxRelay(JdbcClient db, TransactionTemplate transactions, BrokerPublisher publisher, ObjectMapper json) {
        this.db = db;
        this.transactions = transactions;
        this.publisher = publisher;
        this.json = json;
    }

    private record Pending(Event event, UUID traceId) {}

    @Scheduled(fixedDelayString = "${incident.outbox.poll-ms:250}")
    public void drain() {
        for (int i = 0; i < 50; i++) {
            if (!Boolean.TRUE.equals(transactions.execute(tx -> publishNext()))) return;
        }
    }

    private boolean publishNext() {
        // Skip locked aggregates, never a predecessor of the same aggregate (even during backoff).
        var next = db.sql("""
                SELECT o.* FROM outbox_events o
                WHERE o.published_at IS NULL AND o.available_at <= now()
                  AND NOT EXISTS (
                    SELECT 1 FROM outbox_events earlier
                    WHERE earlier.tenant_id = o.tenant_id AND earlier.aggregate_id = o.aggregate_id
                      AND earlier.published_at IS NULL AND earlier.sequence_id < o.sequence_id)
                ORDER BY o.sequence_id LIMIT 1 FOR UPDATE OF o SKIP LOCKED
                """).query((rs, row) -> new Pending(new Event(rs.getObject("event_id", UUID.class),
                        rs.getObject("tenant_id", UUID.class), rs.getObject("aggregate_id", UUID.class),
                        rs.getString("event_type"), rs.getTimestamp("created_at").toInstant(),
                        json.readTree(rs.getString("payload"))), rs.getObject("trace_id", UUID.class))).optional();
        if (next.isEmpty()) return false;
        Pending pending = next.get();
        UUID id = pending.event().eventId();
        try {
            publisher.publish(pending.event(), pending.traceId());
        } catch (RuntimeException failure) {
            db.sql("""
                    UPDATE outbox_events SET attempts = attempts + 1,
                        available_at = clock_timestamp() + least(30, power(2, least(attempts, 5))) * interval '1 second'
                    WHERE event_id = ?
                    """).param(id).update();
            LOG.warn("Outbox delivery deferred for {} ({})", id, failure.getClass().getSimpleName());
            return false;
        }
        db.sql("UPDATE outbox_events SET published_at = clock_timestamp() WHERE event_id = ?").param(id).update();
        return true;
    }
}
