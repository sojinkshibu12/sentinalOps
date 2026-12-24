package io.sentinelops.incident.infrastructure.kafka;

import io.sentinelops.incident.infrastructure.JdbcIncidentStore;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.ObjectMapper;

@Component
class PredictionHandler {
    private final JdbcClient db;
    private final ObjectMapper json;
    private final IncidentPipeline pipeline;
    private final JdbcIncidentStore store;

    PredictionHandler(JdbcClient db, ObjectMapper json, IncidentPipeline pipeline, JdbcIncidentStore store) {
        this.db = db;
        this.json = json;
        this.pipeline = pipeline;
        this.store = store;
    }

    @Transactional
    @KafkaListener(topics = "ai.prediction.v1", groupId = "incident-predictions-v1")
    public void consume(ConsumerRecord<String, byte[]> record) {
        if (record.value() == null) throw new IllegalArgumentException("Empty prediction");
        var p = json.readValue(record.value(), Prediction.class);
        if (p == null) throw new IllegalArgumentException("Empty prediction");
        if (p.mode().equals("shadow")) return;
        UUID tenant = p.tenant_id();
        UUID source = db.sql("SELECT id FROM sources WHERE tenant_id=? AND resource_id=? FOR UPDATE")
                .params(tenant,p.source()).query(UUID.class).optional()
                .orElseThrow(() -> new IllegalStateException("Unregistered prediction source"));
        if (!(tenant + ":" + source).equals(record.key()) && !(tenant + ":" + p.source()).equals(record.key()))
            throw new IllegalArgumentException("Mismatched prediction key");
        if (p.observed_at().isAfter(Instant.now().plusSeconds(60))) throw new IllegalArgumentException("Future prediction");
        var time = Timestamp.from(p.observed_at());
        if (p.missing_data()) {
            db.sql("""
                    INSERT INTO partial_windows(tenant_id,source_id,event_id,observed_at,prediction)
                    VALUES (?,?,?,?,CAST(? AS jsonb)) ON CONFLICT DO NOTHING
                    """).params(tenant,source,p.event_id(),time,json.writeValueAsString(p)).update();
            return;
        }
        int added = db.sql("""
                INSERT INTO prediction_windows(tenant_id,source_id,event_id,observed_at,anomaly,score,prediction)
                SELECT ?,?,?,?,?,?,CAST(? AS jsonb)
                WHERE NOT EXISTS (SELECT 1 FROM prediction_windows
                    WHERE tenant_id=? AND source_id=? AND observed_at>=?)
                ON CONFLICT DO NOTHING
                """).params(tenant,source,p.event_id(),time,p.anomaly(),p.score(),json.writeValueAsString(p),
                        tenant,source,time).update();
        if (added == 0) return;
        var windows = db.sql("""
                SELECT prediction FROM prediction_windows
                WHERE tenant_id=? AND source_id=? AND observed_at > COALESCE(
                    (SELECT max(resolved_at) FROM incidents WHERE tenant_id=? AND source_id=?
                        AND rule_id='persistent-anomaly'), '-infinity'::timestamptz)
                ORDER BY observed_at DESC LIMIT 3
                """).params(tenant,source,tenant,source)
                .query((rs,row) -> json.readValue(rs.getString(1),Prediction.class)).list();
        var anomalies = windows.stream().filter(Prediction::anomaly).toList();
        if (windows.size()!=3 || anomalies.size()<2) return;
        int impact = anomalies.stream().mapToInt(Prediction::impact).max().orElseThrow();
        String severity = List.of("LOW","MEDIUM","HIGH","CRITICAL").get(impact);
        var guidance = guidance(anomalies);
        var created = db.sql("""
                INSERT INTO incidents(tenant_id,source_id,rule_id,severity,explanation,guidance)
                SELECT ?,?,'persistent-anomaly',?,'At least two of three valid windows were anomalous.',CAST(? AS jsonb)
                WHERE NOT EXISTS (SELECT 1 FROM incidents WHERE tenant_id=? AND source_id=?
                    AND rule_id IN ('cpu-high','persistent-anomaly') AND status <> 'RESOLVED')
                ON CONFLICT DO NOTHING RETURNING id
                """).params(tenant,source,severity,json.writeValueAsString(guidance),tenant,source)
                .query(UUID.class).optional();
        if (created.isEmpty()) return;
        UUID id = created.get();
        db.sql("""
                INSERT INTO incident_evidence(tenant_id,incident_id,finding_id,finding)
                VALUES (?,?,?,CAST(? AS jsonb))
                """).params(tenant,id,p.event_id(),json.writeValueAsString(Map.of("type","prediction.persistence.v1",
                        "eventId",p.event_id(),"windows",windows,"recommendations",guidance))).update();
        pipeline.changed(tenant,store.find(tenant,id),EventConsumers.trace(record),"OPENED","incident.opened.v1");
    }

    private Map<String,Object> guidance(List<Prediction> anomalies) {
        var keys = new TreeSet<String>();
        anomalies.forEach(p -> keys.addAll(p.problems()));
        if (keys.isEmpty()) keys.add("unclassified");
        var templates = db.sql("""
                SELECT problem,revision,investigation FROM recommendation_templates
                WHERE problem IN (:keys) ORDER BY problem
                """).param("keys",keys).query((rs,n) -> Map.<String,Object>of(
                    "problem",rs.getString(1),"revision",rs.getInt(2),"investigation",rs.getString(3))).list();
        if (templates.size()!=keys.size()) throw new IllegalArgumentException("Unknown recommendation");
        return Map.of("runbookId","incident-investigation","revision",1,"requiresApproval",true,
                "recommendations",templates,"steps",templates.stream().map(t -> t.get("investigation")).toList());
    }
}
