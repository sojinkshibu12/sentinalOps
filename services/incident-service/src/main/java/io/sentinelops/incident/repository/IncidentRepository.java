package io.sentinelops.incident.repository;

import io.sentinelops.incident.domain.Incident;
import java.util.Optional;
import java.util.UUID;

public interface IncidentRepository {
    Optional<Incident> findById(UUID id);

    /** Atomically store the incident and its history if the version matches. Zero means absent. */
    boolean saveIfVersion(Incident incident, int expectedVersion);
}
