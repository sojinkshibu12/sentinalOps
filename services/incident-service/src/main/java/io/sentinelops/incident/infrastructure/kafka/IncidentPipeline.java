package io.sentinelops.incident.infrastructure.kafka;

import io.sentinelops.incident.domain.CpuWindow;
import io.sentinelops.incident.domain.Incident;
import io.sentinelops.incident.infrastructure.JdbcIncidentStore;
import java.util.Map;
import java.util.UUID;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.ObjectMapper;

import static io.sentinelops.incident.infrastructure.kafka.EventConsumers.*;

@Component
@Transactional
class IncidentPipeline {
    private final DependencyAnalysis analysis;
    private final OutboxWriter outbox;
    private final JdbcClient db;
    private final ObjectMapper json;
    private final JdbcIncidentStore incidents;

    IncidentPipeline(JdbcClient db, ObjectMapper json, JdbcIncidentStore incidents, OutboxWriter outbox, DependencyAnalysis analysis) {
        this.analysis = analysis;
        this.outbox = outbox;
        this.db = db;
        this.json = json;
        this.incidents = incidents;
    }

    public void window(Event event, UUID trace, CpuWindow window) {
        if (!claim(event, WINDOWS)) return;
        requireSource(event, window);
        outbox.enqueue(event.tenantId(), event.aggregateId(), trace, "ai.score.v1", new Score(window, window.score()));
    }

    public void score(Event event, UUID trace, Score score) {
        if (!claim(event, SCORES)) return;
        requireSource(event, score.window());
        if (score.score() == 0) return;
        UUID tenant = event.tenantId();
        db.sql("SELECT id FROM sources WHERE tenant_id=? AND id=? FOR UPDATE")
                .params(tenant,event.aggregateId()).query(UUID.class).single();
        if (db.sql("SELECT EXISTS(SELECT 1 FROM incidents WHERE tenant_id=? AND source_id=? AND rule_id='persistent-anomaly' AND status <> 'RESOLVED')")
                .params(tenant,event.aggregateId()).query(Boolean.class).single()) return;
        UUID id = db.sql("""
                INSERT INTO incidents (tenant_id, source_id, rule_id, explanation, guidance)
                SELECT ?, ?, 'cpu-high', 'Three consecutive CPU readings reached at least 90%.',
                    jsonb_build_object('runbookId','cpu-investigation','revision',revision,
                      'requiresApproval',true,'steps',jsonb_build_array(investigation),
                      'recommendations',jsonb_build_array(to_jsonb(t)))
                FROM recommendation_templates t WHERE problem='high-cpu'
                ON CONFLICT (tenant_id, source_id, rule_id) WHERE status <> 'RESOLVED'
                DO UPDATE SET version = incidents.version + 1 RETURNING id
                """).params(tenant, event.aggregateId()).query(UUID.class).single();
        var finding = Map.of("eventId", event.eventId(), "type", "anomaly.detected.v1",
                "detectedAt", event.occurredAt(), "resourceId", score.window().resourceId(), "ruleId", "cpu-high",
                "revision", 1, "threshold", 90, "severity", "HIGH", "samples", score.window().samples());
        evidence(event, id, finding);
        Incident updated = incidents.find(tenant, id);
        if (updated.version() == 1) {
            changed(tenant, updated, trace, "OPENED", "incident.opened.v1");
        } else {
            changed(tenant, updated, trace, "EVIDENCE_ADDED", "incident.evidence-added.v1");
        }
    }

    public void change(Event event, UUID trace, Incident snapshot) {
        if (!event.aggregateId().equals(snapshot.incidentId()) || snapshot.version() < 1) {
            throw new IllegalArgumentException("Invalid incident snapshot");
        }
        if (!claim(event, CHANGES) || !event.type().equals("incident.opened.v1")) return;
        var actual = incidents.find(event.tenantId(), event.aggregateId());
        if (!actual.sourceId().equals(snapshot.sourceId()) || !actual.ruleId().equals(snapshot.ruleId())
                || snapshot.status() != Incident.Status.OPEN || snapshot.version() != 1) {
            throw new IllegalArgumentException("Inconsistent opening event");
        }
        if (actual.ruleId().equals("persistent-anomaly")) {
            outbox.enqueue(event.tenantId(), event.aggregateId(), trace, "rca.result.v1",
                    analysis.analyze(event.tenantId(), event.aggregateId(), actual.resourceId(), snapshot.version()));
            return;
        }
        outbox.enqueue(event.tenantId(), event.aggregateId(), trace, "rca.result.v1",
                new Result(snapshot.version(), "CPU saturation may reflect increased load or a busy process. "
                        + "Compare traffic and process CPU before drawing a conclusion.", null));
    }

    public void result(Event event, UUID trace, Result result) {
        if (!claim(event, RESULTS)) return;
        UUID tenant = event.tenantId();
        UUID id = event.aggregateId();
        int updated = db.sql("""
                UPDATE incidents SET version = version + 1
                WHERE tenant_id = ? AND id = ? AND version >= ?
                """).params(tenant, id, result.basisVersion()).update();
        if (updated != 1) throw new IllegalStateException("Incident version not available");
        var finding = new java.util.HashMap<String,Object>(Map.of("eventId", event.eventId(), "type", event.type(),
                "basisVersion", result.basisVersion(), "hypothesis", result.hypothesis()));
        if (result.ranking()!=null) finding.put("ranking",result.ranking());
        evidence(event,id,finding);
        changed(tenant, incidents.find(tenant, id), trace, "RCA_ADDED", "incident.rca-added.v1");
    }

    private boolean claim(Event event, String group) {
        return db.sql("""
                INSERT INTO processed_events(tenant_id, consumer, event_id) VALUES (?, ?, ?)
                ON CONFLICT DO NOTHING
                """).params(event.tenantId(), group, event.eventId()).update() == 1;
    }

    private void requireSource(Event event, CpuWindow window) {
        boolean exists = db.sql("""
                SELECT EXISTS(SELECT 1 FROM sources WHERE tenant_id = ? AND id = ? AND resource_id = ?)
                """).params(event.tenantId(), event.aggregateId(), window.resourceId()).query(Boolean.class).single();
        if (!exists) throw new IllegalStateException("Matching source not available");
    }

    private void evidence(Event event, UUID id, Object finding) {
        db.sql("""
                INSERT INTO incident_evidence(tenant_id, incident_id, finding_id, finding)
                VALUES (?, ?, ?, CAST(? AS jsonb))
                """).params(event.tenantId(), id, event.eventId(), json.writeValueAsString(finding)).update();
    }

    public void changed(UUID tenant, Incident snapshot, UUID trace, String action, String type) {
        db.sql("""
                INSERT INTO audit_logs(tenant_id, incident_id, version, actor, action)
                VALUES (?, ?, ?, 'system', ?)
                """).params(tenant, snapshot.incidentId(), snapshot.version(), action).update();
        outbox.enqueue(tenant, snapshot.incidentId(), trace, type, snapshot);
    }
}
