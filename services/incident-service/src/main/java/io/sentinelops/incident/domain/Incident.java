package io.sentinelops.incident.domain;

import io.sentinelops.incident.exception.IncidentConflict;
import java.time.Instant;
import java.util.UUID;

public record Incident(UUID incidentId, UUID sourceId, String resourceId, String ruleId,
                       String severity, Status status, int version, Instant openedAt,
                       Instant acknowledgedAt, Instant resolvedAt) {
    public enum Status { OPEN, ACKNOWLEDGED, RESOLVED }

    public void requireTransition(Status target, int expectedVersion, String note) {
        if (version != expectedVersion) {
            throw new IncidentConflict("Stale incident version");
        }
        if (!(status == Status.OPEN && target == Status.ACKNOWLEDGED
                || status == Status.ACKNOWLEDGED && target == Status.RESOLVED)) {
            throw new IncidentConflict("Cannot transition from " + status + " to " + target);
        }
        if (target == Status.RESOLVED && note == null
                || note != null && (note.isBlank() || note.codePointCount(0, note.length()) > 2000)) {
            throw new IllegalArgumentException("Invalid transition note");
        }
    }
}
