package io.sentinelops.incident.infrastructure.kafka;

import java.util.UUID;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.ObjectMapper;

@Component
@Transactional(propagation = Propagation.MANDATORY)
public class OutboxWriter {
    private final JdbcClient db;
    private final ObjectMapper json;

    public OutboxWriter(JdbcClient db, ObjectMapper json) {
        this.db = db;
        this.json = json;
    }

    public void enqueue(UUID tenant, UUID aggregate, UUID trace, String type, Object payload) {
        db.sql("""
                INSERT INTO outbox_events(tenant_id, aggregate_id, trace_id, event_type, payload)
                VALUES (?, ?, ?, ?, CAST(? AS jsonb))
                """).params(tenant, aggregate, trace, type, json.writeValueAsString(payload)).update();
    }
}
