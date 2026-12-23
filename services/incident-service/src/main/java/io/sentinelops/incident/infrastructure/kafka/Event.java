package io.sentinelops.incident.infrastructure.kafka;

import java.time.Instant;
import java.util.UUID;
import tools.jackson.databind.JsonNode;

public record Event(UUID eventId, UUID tenantId, UUID aggregateId, String type, Instant occurredAt, JsonNode payload) {
    public Event {
        if (eventId == null || tenantId == null || aggregateId == null || type == null
                || occurredAt == null || payload == null || !payload.isObject()) {
            throw new IllegalArgumentException("Incomplete event");
        }
    }

    String key() {
        return tenantId + ":" + aggregateId;
    }

    String topic() {
        return switch (type) {
            case "source.created.v1", "ai.score.v1", "rca.result.v1" -> type;
            case "incident.opened.v1", "incident.evidence-added.v1", "incident.acknowledged.v1",
                 "incident.feedback.v1", "incident.resolved.v1", "incident.rca-added.v1" -> "incident.changed.v1";
            default -> throw new IllegalArgumentException("Unknown outbox event type");
        };
    }
}
