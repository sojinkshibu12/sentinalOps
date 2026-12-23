package io.sentinelops.incident.repository;

import io.sentinelops.incident.domain.*;
import java.util.List;
import java.util.UUID;

public interface IncidentRepository {
    Dashboard dashboard(UUID tenant);
    List<Incident> incidents(UUID tenant, Incident.Status status, String resource, Cursor after, int limit);
    Report report(UUID tenant, UUID id);
    Incident feedback(Actor actor, UUID id, int version, String problem, boolean helpful, String note);
    Incident transition(Actor actor, UUID id, Incident.Status target, int expectedVersion, String note);
}
