package io.sentinelops.incident.dto;

public record TransitionRequest(Target status, int expectedVersion, String note) {
    public enum Target { ACKNOWLEDGED, RESOLVED }

    public TransitionRequest {
        if (status == null || expectedVersion < 1) {
            throw new IllegalArgumentException("A target status and positive version are required");
        }
    }
}
