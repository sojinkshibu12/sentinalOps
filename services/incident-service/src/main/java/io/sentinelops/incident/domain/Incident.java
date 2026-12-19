package io.sentinelops.incident.domain;

import io.sentinelops.incident.exception.IncidentConflict;
import java.time.Instant;
import java.util.List;
import java.util.Objects;
import java.util.UUID;

public record Incident(UUID id, List<Change> history) {
    public enum Status { OPEN, ACKNOWLEDGED, RESOLVED }

    public record Change(Status status, String actor, Instant recordedAt, String note) {
        public Change {
            Objects.requireNonNull(status);
            Objects.requireNonNull(recordedAt);
            if (actor == null || actor.isBlank()) {
                throw new IllegalArgumentException("Actor is required");
            }
            if (note != null && (note.isBlank() || note.codePointCount(0, note.length()) > 2000)) {
                throw new IllegalArgumentException("A note must contain 1 to 2000 characters");
            }
            if (status == Status.RESOLVED && note == null) {
                throw new IllegalArgumentException("Resolution requires a note");
            }
        }
    }

    public Incident {
        Objects.requireNonNull(id);
        history = List.copyOf(history);
        if (history.isEmpty() || history.getFirst().status() != Status.OPEN) {
            throw new IllegalArgumentException("History must start with OPEN");
        }
        for (int i = 1; i < history.size(); i++) {
            Status previous = history.get(i - 1).status();
            Status next = history.get(i).status();
            if (!(previous == Status.OPEN && next == Status.ACKNOWLEDGED
                    || previous == Status.ACKNOWLEDGED && next == Status.RESOLVED)) {
                throw new IncidentConflict("Cannot transition from " + previous + " to " + next);
            }
        }
    }

    public static Incident open(UUID id, Instant now) {
        return new Incident(id, List.of(new Change(Status.OPEN, "system", now, null)));
    }

    public int version() {
        return history.size();
    }

    public Status status() {
        return history.getLast().status();
    }

    public Incident transition(Change change) {
        var updated = new java.util.ArrayList<>(history);
        updated.add(change);
        return new Incident(id, updated);
    }
}
