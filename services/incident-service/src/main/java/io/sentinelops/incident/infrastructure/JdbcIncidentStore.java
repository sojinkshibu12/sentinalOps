package io.sentinelops.incident.infrastructure;

import io.sentinelops.incident.domain.*;
import io.sentinelops.incident.infrastructure.kafka.OutboxWriter;
import io.sentinelops.incident.exception.IncidentConflict;
import io.sentinelops.incident.repository.IncidentRepository;
import io.sentinelops.incident.repository.SourceRepository;
import java.sql.Timestamp;
import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;
import java.util.UUID;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;

@Repository
public class JdbcIncidentStore implements IncidentRepository, SourceRepository {
    private static final String INCIDENTS = """
            SELECT i.id, i.source_id, s.resource_id, i.rule_id, i.severity, i.status, i.version,
                   i.opened_at, i.acknowledged_at, i.resolved_at
            FROM incidents i
            JOIN sources s ON (s.tenant_id, s.id) = (i.tenant_id, i.source_id)
            WHERE i.tenant_id = :tenant
            """;
    private static final RowMapper<Incident> INCIDENT = (rs, row) -> {
        Timestamp ack = rs.getTimestamp("acknowledged_at");
        Timestamp resolved = rs.getTimestamp("resolved_at");
        return new Incident(rs.getObject("id", UUID.class), rs.getObject("source_id", UUID.class),
                rs.getString("resource_id"), rs.getString("rule_id"), rs.getString("severity"),
                Incident.Status.valueOf(rs.getString("status")), rs.getInt("version"),
                rs.getTimestamp("opened_at").toInstant(), ack == null ? null : ack.toInstant(),
                resolved == null ? null : resolved.toInstant());
    };
    private static final RowMapper<Source> SOURCE = (rs, row) -> new Source(
            rs.getObject("id", UUID.class), rs.getString("name"),
            rs.getString("resource_id"), rs.getTimestamp("created_at").toInstant());

    private final OutboxWriter outbox;
    private final JdbcClient db;
    private final ObjectMapper json;

    public JdbcIncidentStore(JdbcClient db, ObjectMapper json, OutboxWriter outbox) {
        this.outbox = outbox;
        this.db = db;
        this.json = json;
    }

    @Override
    @Transactional
    public Source create(Actor actor, String name, String resourceId) {
        if (!db.sql("SELECT EXISTS (SELECT 1 FROM tenants WHERE id = ?)")
                .param(actor.tenantId()).query(Boolean.class).single()) {
            throw new NoSuchElementException("Tenant not found");
        }
        Source source = db.sql("""
                INSERT INTO sources (tenant_id, name, resource_id)
                VALUES (:tenant, :name, :resource)
                ON CONFLICT (tenant_id, resource_id) DO NOTHING RETURNING *
                """).param("tenant", actor.tenantId()).param("name", name).param("resource", resourceId)
                .query(SOURCE).optional().orElseThrow(() -> new IncidentConflict("Resource already registered"));
        db.sql("""
                INSERT INTO audit_logs (tenant_id, source_id, actor, action)
                VALUES (?, ?, ?, 'SOURCE_CREATED')
                """).params(actor.tenantId(), source.sourceId(), actor.subject()).update();
        outbox.enqueue(actor.tenantId(), source.sourceId(), UUID.randomUUID(), "source.created.v1", source);
        return source;
    }

    @Override
    public List<Source> sources(UUID tenant, Cursor after, int limit) {
        String sql = "SELECT * FROM sources WHERE tenant_id = :tenant"
                + (after == null ? "" : " AND (created_at, id) < (:time, :id)")
                + " ORDER BY created_at DESC, id DESC LIMIT :limit";
        return page(sql, tenant, after, limit).query(SOURCE).list();
    }

    @Override
    public Dashboard dashboard(UUID tenant) {
        return db.sql("""
                SELECT count(*) FILTER (WHERE status = 'OPEN'),
                       count(*) FILTER (WHERE status = 'ACKNOWLEDGED'),
                       count(*) FILTER (WHERE status = 'RESOLVED')
                FROM incidents WHERE tenant_id = ?
                """).param(tenant).query((rs, row) ->
                        new Dashboard(rs.getLong(1), rs.getLong(2), rs.getLong(3))).single();
    }

    @Override
    public List<Incident> incidents(UUID tenant, Incident.Status status, String resource, Cursor after, int limit) {
        String sql = INCIDENTS
                + (status == null ? "" : " AND i.status = :status")
                + (resource == null ? "" : " AND s.resource_id = :resource")
                + (after == null ? "" : " AND (i.opened_at, i.id) < (:time, :id)")
                + " ORDER BY i.opened_at DESC, i.id DESC LIMIT :limit";
        var query = page(sql, tenant, after, limit);
        if (status != null) query.param("status", status.name());
        if (resource != null) query.param("resource", resource);
        return query.query(INCIDENT).list();
    }

    private JdbcClient.StatementSpec page(String sql, UUID tenant, Cursor after, int limit) {
        var query = db.sql(sql).param("tenant", tenant).param("limit", limit);
        if (after != null) query.param("time", Timestamp.from(after.time())).param("id", after.id());
        return query;
    }

    @Override
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Report report(UUID tenant, UUID id) {
        Incident incident = find(tenant, id);
        var evidence = db.sql("""
                SELECT finding FROM incident_evidence WHERE tenant_id = ? AND incident_id = ?
                ORDER BY recorded_at, finding_id
                """).params(tenant, id).query((rs, row) -> object(rs.getString(1))).list();
        var history = db.sql("""
                SELECT jsonb_strip_nulls(jsonb_build_object('actor', actor, 'action', action,
                    'note', note, 'version', version, 'recordedAt', recorded_at,
                    'problem', problem, 'helpful', helpful))
                FROM audit_logs LEFT JOIN recommendation_feedback USING(tenant_id,incident_id,version)
                WHERE tenant_id = ? AND incident_id = ? ORDER BY version
                """).params(tenant, id).query((rs, row) -> object(rs.getString(1))).list();
        return db.sql("SELECT explanation, guidance FROM incidents WHERE tenant_id = ? AND id = ?")
                .params(tenant, id).query((rs, row) -> new Report(incident, rs.getString("explanation"),
                        object(rs.getString("guidance")), evidence, history)).single();
    }

    private Map<String, Object> object(String value) {
        return json.readValue(value, new TypeReference<>() {});
    }

    @Override
    @Transactional
    public Incident transition(Actor actor, UUID id, Incident.Status target, int expectedVersion, String note) {
        UUID tenant = actor.tenantId();
        Incident current = find(tenant, id);
        current.requireTransition(target, expectedVersion, note);
        int changed = db.sql("""
                UPDATE incidents SET version = version + 1, status = :target,
                    acknowledged_at = CASE WHEN :target = 'ACKNOWLEDGED' THEN now() ELSE acknowledged_at END,
                    resolved_at = CASE WHEN :target = 'RESOLVED' THEN now() ELSE NULL END
                WHERE tenant_id = :tenant AND id = :id AND version = :expected
                """).param("target", target.name()).param("tenant", tenant).param("id", id)
                .param("expected", expectedVersion).update();
        if (changed != 1) throw new IncidentConflict("Incident changed during update");
        Incident updated = find(tenant, id);
        db.sql("""
                INSERT INTO audit_logs (tenant_id, incident_id, version, actor, action, note)
                VALUES (?, ?, ?, ?, ?, ?)
                """).params(tenant, id, updated.version(), actor.subject(), target.name(), note).update();
        String type = target == Incident.Status.RESOLVED ? "incident.resolved.v1" : "incident.acknowledged.v1";
        outbox.enqueue(tenant, id, UUID.randomUUID(), type, updated);
        return updated;
    }

    @Override
    @Transactional
    public Incident feedback(Actor actor, UUID id, int version, String problem, boolean helpful, String note) {
        UUID tenant = actor.tenantId();
        find(tenant,id);
        if (note != null && note.isBlank()) throw new IllegalArgumentException("Empty feedback note");
        boolean suggested = db.sql("""
                SELECT EXISTS (SELECT FROM incidents i,
                  jsonb_array_elements(i.guidance->'recommendations') r
                  WHERE tenant_id=? AND id=? AND r->>'problem'=?)
                """).params(tenant,id,problem).query(Boolean.class).single();
        if (!suggested) throw new IllegalArgumentException("Recommendation not attached");
        if (db.sql("UPDATE incidents SET version=version+1 WHERE tenant_id=? AND id=? AND version=?")
                .params(tenant,id,version).update()!=1) throw new IncidentConflict("Stale incident version");
        var updated = find(tenant,id);
        db.sql("""
                INSERT INTO audit_logs(tenant_id,incident_id,version,actor,action,note)
                VALUES (?,?,?,?,'FEEDBACK',?)
                """).params(tenant,id,updated.version(),actor.subject(),note).update();
        db.sql("INSERT INTO recommendation_feedback VALUES (?,?,?,?,?)")
                .params(tenant,id,updated.version(),problem,helpful).update();
        outbox.enqueue(tenant,id,UUID.randomUUID(),"incident.feedback.v1",updated);
        return updated;
    }

    public Incident find(UUID tenant, UUID id) {
        return db.sql(INCIDENTS + " AND i.id = :id").param("tenant", tenant).param("id", id)
                .query(INCIDENT).optional().orElseThrow(NoSuchElementException::new);
    }
}
