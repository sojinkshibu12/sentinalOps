package io.sentinelops.incident.application;

import io.sentinelops.incident.domain.*;
import io.sentinelops.incident.repository.IncidentRepository;
import io.sentinelops.incident.repository.SourceRepository;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Base64;
import java.util.List;
import java.util.UUID;
import java.util.function.Function;

public record IncidentManagement(IncidentRepository incidents, SourceRepository sources, io.sentinelops.incident.repository.MonitoringRepository monitoring, io.sentinelops.incident.repository.EndpointRepository endpoints) {
    public record Page<T>(List<T> items, String nextCursor) {}
    public java.util.Map<String,Object> monitor(UUID tenant,int hours,String resource,String scope) {
        return monitoring.snapshot(tenant,hours,resource,scope);
    }

    public String revision(UUID tenant) { return monitoring.revision(tenant); }

    public List<java.util.Map<String,Object>> monitors(UUID tenant) { return endpoints.monitors(tenant); }
    public UUID connect(Actor actor, String name, String resource, String kind, String url) {
        return endpoints.connect(actor,name,resource,kind,url);
    }
    public void configure(Actor actor, UUID id, String kind, String url) { endpoints.configure(actor,id,kind,url); }
    public void command(Actor actor, UUID id, String action) { endpoints.command(actor,id,action); }

    public Source create(Actor actor, String name, String resourceId) {
        return sources.create(actor, name.strip(), resourceId);
    }

    public Page<Source> sources(UUID tenant, int limit, String cursor) {
        return page(sources.sources(tenant, decode(cursor), limit + 1), limit,
                s -> new Cursor(s.createdAt(), s.sourceId()));
    }

    public Page<Incident> incidents(UUID tenant, Incident.Status status, String resource, int limit, String cursor) {
        return page(incidents.incidents(tenant, status, resource, decode(cursor), limit + 1), limit,
                i -> new Cursor(i.openedAt(), i.incidentId()));
    }

    public Dashboard dashboard(UUID tenant) {
        return incidents.dashboard(tenant);
    }

    public Report report(UUID tenant, UUID id) {
        return incidents.report(tenant, id);
    }

    public Incident feedback(Actor actor, UUID id, int version, String problem, boolean helpful, String note) {
        return incidents.feedback(actor,id,version,problem,helpful,note);
    }

    public Incident acknowledge(Actor actor, UUID id, int version, String note) {
        return incidents.transition(actor, id, Incident.Status.ACKNOWLEDGED, version, note);
    }

    public Incident resolve(Actor actor, UUID id, int version, String note) {
        return incidents.transition(actor, id, Incident.Status.RESOLVED, version, note);
    }

    private static Cursor decode(String token) {
        if (token == null) return null;
        if (token.length() > 128) throw new IllegalArgumentException("Invalid cursor");
        String decoded = new String(Base64.getUrlDecoder().decode(token), StandardCharsets.UTF_8);
        String[] fields = decoded.split("/", -1);
        if (fields.length != 2) throw new IllegalArgumentException("Invalid cursor");
        return new Cursor(Instant.parse(fields[0]), UUID.fromString(fields[1]));
    }

    private static <T> Page<T> page(List<T> rows, int limit, Function<T, Cursor> key) {
        if (rows.size() <= limit) return new Page<>(rows, null);
        Cursor last = key.apply(rows.get(limit - 1));
        String value = last.time() + "/" + last.id();
        return new Page<>(rows.subList(0, limit),
                Base64.getUrlEncoder().withoutPadding().encodeToString(value.getBytes(StandardCharsets.UTF_8)));
    }
}
