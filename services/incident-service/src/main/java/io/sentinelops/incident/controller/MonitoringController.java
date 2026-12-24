package io.sentinelops.incident.controller;

import io.sentinelops.incident.application.IncidentManagement;
import jakarta.validation.constraints.Pattern;
import java.io.IOException;
import java.time.Instant;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

@RestController
@RequestMapping("/api/v1")
class MonitoringController {
    private final IncidentManagement service;

    MonitoringController(IncidentManagement service) { this.service = service; }

    @GetMapping("/monitoring")
    public Map<String,Object> snapshot(@AuthenticationPrincipal Jwt jwt,
            @RequestParam(defaultValue="1") int hours, @RequestParam(defaultValue="all") String scope,
            @RequestParam(defaultValue="") @Pattern(regexp="(?:[a-z0-9][a-z0-9._-]{0,127})?") String resource) {
        if (!Set.of("projects","all").contains(scope)) throw new IllegalArgumentException("Unknown scope");
        if (!Set.of(1,6,24).contains(hours)) throw new IllegalArgumentException("Unknown time range");
        return service.monitor(UUID.fromString(jwt.getClaimAsString("tenant_id")),hours,resource,scope);
    }

    @GetMapping(value="/events", produces="text/event-stream")
    public SseEmitter events(@AuthenticationPrincipal Jwt jwt) {
        UUID tenant = UUID.fromString(jwt.getClaimAsString("tenant_id"));
        var stream = new SseEmitter(60000L);
        var closed = new AtomicBoolean();
        stream.onCompletion(() -> closed.set(true));
        stream.onTimeout(() -> closed.set(true));
        stream.onError(error -> closed.set(true));
        Thread.startVirtualThread(() -> {
            try {
                String last = null;
                for (int i=0; i<18 && !closed.get() && Instant.now().isBefore(jwt.getExpiresAt()); i++) {
                    String current = service.revision(tenant);
                    if (!current.equals(last)) {
                        stream.send(SseEmitter.event().name("revision").data(current));
                        last = current;
                    } else if (i%4 == 0) {
                        stream.send(SseEmitter.event().comment("heartbeat"));
                    }
                    Thread.sleep(3000);
                }
                if (!closed.get()) stream.complete();
            } catch (InterruptedException ex) {
                Thread.currentThread().interrupt();
                stream.complete();
            } catch (IOException | RuntimeException ex) {
                if (!closed.get()) stream.completeWithError(ex);
            }
        });
        return stream;
    }
}
