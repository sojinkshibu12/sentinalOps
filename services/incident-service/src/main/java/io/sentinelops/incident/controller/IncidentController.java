package io.sentinelops.incident.controller;

import io.sentinelops.incident.application.IncidentManagement;
import io.sentinelops.incident.application.IncidentManagement.Page;
import io.sentinelops.incident.domain.*;
import io.sentinelops.incident.dto.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
public class IncidentController {
    private final IncidentManagement service;

    public IncidentController(IncidentManagement service) {
        this.service = service;
    }

    private Actor actor(Jwt jwt) {
        return new Actor(UUID.fromString(jwt.getClaimAsString("tenant_id")), jwt.getSubject());
    }

    public record Endpoint(@NotNull UUID sourceId, @NotBlank String kind, @NotBlank @Size(max=1024) String url) {}

    @GetMapping("/monitors")
    public java.util.Map<String,Object> monitors(@AuthenticationPrincipal Jwt jwt) {
        return java.util.Map.of("items",service.monitors(actor(jwt).tenantId()),
            "publicHttps",Boolean.parseBoolean(System.getenv("MONITOR_PUBLIC_HTTPS")),
            "origins",System.getenv().getOrDefault("MONITOR_ORIGINS",""));
    }

    public record Project(@NotNull @Valid CreateSourceRequest source, @NotBlank String kind,
                          @NotBlank @Size(max=1024) String url) {}

    @PostMapping("/monitors/projects")
    @ResponseStatus(HttpStatus.CREATED)
    public java.util.Map<String,UUID> connect(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody Project request) {
        return java.util.Map.of("sourceId",service.connect(actor(jwt),request.source().name(),
            request.source().resourceId(),request.kind(),request.url()));
    }

    @PostMapping("/monitors")
    public java.util.Map<String,Boolean> configure(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody Endpoint request) {
        service.configure(actor(jwt),request.sourceId(),request.kind(),request.url());
        return java.util.Map.of("configured",true);
    }

    @PostMapping("/monitors/{id}/{action}")
    public java.util.Map<String,Boolean> command(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id,
                                                @PathVariable String action) {
        service.command(actor(jwt),id,action);
        return java.util.Map.of("accepted",true);
    }

    @PostMapping("/sources")
    @ResponseStatus(HttpStatus.CREATED)
    public Source create(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody CreateSourceRequest request) {
        return service.create(actor(jwt), request.name(), request.resourceId());
    }

    @GetMapping("/sources")
    public Page<Source> sources(@AuthenticationPrincipal Jwt jwt,
                                @RequestParam(defaultValue = "25") @Min(1) @Max(100) int limit,
                                @RequestParam(required = false) String cursor) {
        return service.sources(actor(jwt).tenantId(), limit, cursor);
    }

    @GetMapping("/dashboard")
    public Dashboard dashboard(@AuthenticationPrincipal Jwt jwt) {
        return service.dashboard(actor(jwt).tenantId());
    }

    @GetMapping("/incidents")
    public Page<Incident> incidents(@AuthenticationPrincipal Jwt jwt,
                                    @RequestParam(required = false) Incident.Status status,
                                    @RequestParam(required = false) @Pattern(regexp = "[a-z0-9][a-z0-9._-]{0,127}") String resourceId,
                                    @RequestParam(defaultValue = "25") @Min(1) @Max(100) int limit,
                                    @RequestParam(required = false) String cursor) {
        return service.incidents(actor(jwt).tenantId(), status, resourceId, limit, cursor);
    }

    @GetMapping("/incidents/{id}")
    public IncidentReport report(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        return new IncidentReport(service.report(actor(jwt).tenantId(), id));
    }

    @PostMapping("/incidents/{id}/feedback")
    public Incident feedback(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id,
                             @Valid @RequestBody FeedbackRequest request) {
        return service.feedback(actor(jwt), id, request.expectedVersion(), request.problem(),
                request.helpful(), request.note());
    }

    @PostMapping("/incidents/{id}/ack")
    public Incident acknowledge(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id,
                                @Valid @RequestBody TransitionRequest request) {
        return service.acknowledge(actor(jwt), id, request.expectedVersion(), request.note());
    }

    @PostMapping("/incidents/{id}/resolve")
    public Incident resolve(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id,
                            @Valid @RequestBody TransitionRequest request) {
        return service.resolve(actor(jwt), id, request.expectedVersion(), request.note());
    }
}
