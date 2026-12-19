package io.sentinelops.incident;

import io.sentinelops.incident.domain.Incident;
import io.sentinelops.incident.exception.IncidentConflict;
import java.time.Instant;
import java.util.UUID;
import org.junit.jupiter.api.Test;

import static io.sentinelops.incident.domain.Incident.Status.*;
import static org.junit.jupiter.api.Assertions.*;

class IncidentLifecycleTest {
    private Incident at(Incident.Status state) {
        return new Incident(UUID.randomUUID(), UUID.randomUUID(), "checkout-01", "cpu-high",
                "HIGH", state, 5, Instant.EPOCH, null, null);
    }

    @Test
    void requiresForwardTransitionsAtTheCurrentVersion() {
        assertDoesNotThrow(() -> at(OPEN).requireTransition(ACKNOWLEDGED, 5, null));
        assertThrows(IncidentConflict.class, () -> at(OPEN).requireTransition(RESOLVED, 5, "Skipped"));
        assertThrows(IncidentConflict.class, () -> at(OPEN).requireTransition(ACKNOWLEDGED, 4, null));
        assertThrows(IncidentConflict.class, () -> at(RESOLVED).requireTransition(ACKNOWLEDGED, 5, null));
    }

    @Test
    void requiresMeaningfulResolutionNotes() {
        assertDoesNotThrow(() -> at(ACKNOWLEDGED).requireTransition(RESOLVED, 5, "Recovered"));
        for (String note : new String[]{null, "  ", "x".repeat(2001)}) {
            assertThrows(IllegalArgumentException.class,
                    () -> at(ACKNOWLEDGED).requireTransition(RESOLVED, 5, note));
        }
    }
}
