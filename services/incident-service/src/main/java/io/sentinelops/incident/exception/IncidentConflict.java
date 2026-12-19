package io.sentinelops.incident.exception;

public final class IncidentConflict extends RuntimeException {
    public IncidentConflict(String message) {
        super(message);
    }
}
