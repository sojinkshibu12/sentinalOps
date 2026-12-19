package io.sentinelops.incident.application;

import io.sentinelops.incident.domain.Incident;
import io.sentinelops.incident.exception.IncidentConflict;
import io.sentinelops.incident.repository.IncidentRepository;
import java.time.Clock;
import java.util.NoSuchElementException;
import java.util.UUID;

public final class TransitionIncident {
    private final IncidentRepository incidents;
    private final Clock clock;

    public TransitionIncident(IncidentRepository incidents, Clock clock) {
        this.incidents = incidents;
        this.clock = clock;
    }

    public Incident execute(UUID id, Incident.Status target, int expectedVersion, String note, String actor) {
        Incident current = incidents.findById(id)
                .orElseThrow(() -> new NoSuchElementException("Incident not found"));
        if (current.version() != expectedVersion) {
            throw new IncidentConflict("Stale incident version");
        }
        Incident updated = current.transition(new Incident.Change(target, actor, clock.instant(), note));
        if (!incidents.saveIfVersion(updated, expectedVersion)) {
            throw new IncidentConflict("Incident changed during update");
        }
        return updated;
    }
}
