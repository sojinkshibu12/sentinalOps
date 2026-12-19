package io.sentinelops.incident.controller;

import io.sentinelops.incident.application.TransitionIncident;
import io.sentinelops.incident.domain.Incident;
import io.sentinelops.incident.dto.TransitionRequest;
import java.security.Principal;
import java.util.UUID;

// Internal adapter until JWT verification and responder authorization are wired.
public final class IncidentController {
    private final TransitionIncident transition;

    public IncidentController(TransitionIncident transition) {
        this.transition = transition;
    }

    public Incident transition(UUID id, TransitionRequest request, Principal principal) {
        var target = switch (request.status()) {
            case ACKNOWLEDGED -> Incident.Status.ACKNOWLEDGED;
            case RESOLVED -> Incident.Status.RESOLVED;
        };
        return transition.execute(id, target, request.expectedVersion(), request.note(), principal.getName());
    }
}
