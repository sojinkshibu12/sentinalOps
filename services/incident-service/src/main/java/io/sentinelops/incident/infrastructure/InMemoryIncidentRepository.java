package io.sentinelops.incident.infrastructure;

import io.sentinelops.incident.domain.Incident;
import io.sentinelops.incident.repository.IncidentRepository;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

public final class InMemoryIncidentRepository implements IncidentRepository {
    private final Map<UUID, Incident> incidents = new HashMap<>();

    @Override
    public synchronized Optional<Incident> findById(UUID id) {
        return Optional.ofNullable(incidents.get(id));
    }

    @Override
    public synchronized boolean saveIfVersion(Incident incident, int expectedVersion) {
        Incident existing = incidents.get(incident.id());
        int actualVersion = existing == null ? 0 : existing.version();
        if (actualVersion != expectedVersion || incident.version() != expectedVersion + 1) {
            return false;
        }
        incidents.put(incident.id(), incident);
        return true;
    }
}
