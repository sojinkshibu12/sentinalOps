package io.sentinelops.incident;

import io.sentinelops.incident.application.TransitionIncident;
import io.sentinelops.incident.controller.IncidentController;
import io.sentinelops.incident.domain.Incident;
import io.sentinelops.incident.dto.TransitionRequest;
import io.sentinelops.incident.exception.IncidentConflict;
import io.sentinelops.incident.infrastructure.InMemoryIncidentRepository;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.UUID;
import org.junit.jupiter.api.Test;

import static io.sentinelops.incident.dto.TransitionRequest.Target.*;
import static org.junit.jupiter.api.Assertions.*;

class IncidentLifecycleTest {
    private final Clock clock = Clock.fixed(Instant.parse("2026-12-19T10:05:00Z"), ZoneOffset.UTC);
    private final UUID id = UUID.randomUUID();
    private final InMemoryIncidentRepository repository = new InMemoryIncidentRepository();
    private final IncidentController controller = new IncidentController(new TransitionIncident(repository, clock));

    IncidentLifecycleTest() {
        repository.saveIfVersion(Incident.open(id, clock.instant()), 0);
    }

    @Test
    void recordsThePrincipalAndServerTimeWithEachTransition() {
        var acknowledged = controller.transition(id, new TransitionRequest(ACKNOWLEDGED, 1, null), () -> "sam");
        var resolved = controller.transition(id, new TransitionRequest(RESOLVED, 2, "Recovered"), () -> "lee");
        assertEquals(Incident.Status.ACKNOWLEDGED, acknowledged.status());
        assertEquals(3, resolved.version());
        assertEquals(new Incident.Change(Incident.Status.RESOLVED, "lee", clock.instant(), "Recovered"),
                resolved.history().getLast());
        assertThrows(IncidentConflict.class, () ->
                controller.transition(id, new TransitionRequest(ACKNOWLEDGED, 3, null), () -> "sam"));
    }

    @Test
    void rejectsSkippedStatesStaleVersionsAndBlankResolutions() {
        assertThrows(IncidentConflict.class, () ->
                controller.transition(id, new TransitionRequest(RESOLVED, 1, "Skipped"), () -> "sam"));
        controller.transition(id, new TransitionRequest(ACKNOWLEDGED, 1, null), () -> "sam");
        assertThrows(IncidentConflict.class, () ->
                controller.transition(id, new TransitionRequest(RESOLVED, 1, "Stale"), () -> "sam"));
        assertThrows(IllegalArgumentException.class, () ->
                controller.transition(id, new TransitionRequest(RESOLVED, 2, " "), () -> "sam"));
        assertEquals(2, repository.findById(id).orElseThrow().version());
    }

    @Test
    void onlyOneWriterCanSaveAgainstTheSameVersion() {
        var snapshot = repository.findById(id).orElseThrow();
        var first = snapshot.transition(new Incident.Change(Incident.Status.ACKNOWLEDGED, "sam", clock.instant(), null));
        var second = snapshot.transition(new Incident.Change(Incident.Status.ACKNOWLEDGED, "lee", clock.instant(), null));
        assertTrue(repository.saveIfVersion(first, 1));
        assertFalse(repository.saveIfVersion(second, 1));
        assertEquals(first, repository.findById(id).orElseThrow());
    }
}
