package io.sentinelops.incident.infrastructure;

import io.sentinelops.incident.repository.MonitoringRepository;
import java.util.Map;
import java.util.UUID;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;

@Repository
class JdbcMonitoring implements MonitoringRepository {
    private final JdbcClient db;
    JdbcMonitoring(JdbcClient db) { this.db = db; }

    @Override
    @Transactional(readOnly=true)
    public Map<String,Object> snapshot(UUID tenant, int hours, String resource, String scope) {
        String scoped = """
            WITH scoped AS (
              SELECT s.*,m.kind,m.enabled,m.version AS model_version FROM sources s
              LEFT JOIN endpoint_monitors m ON m.tenant_id=s.tenant_id AND m.source_id=s.id
              WHERE s.tenant_id=:tenant AND (:scope='all' OR m.kind IN ('http','json'))
            )
            """;
        var services = db.sql(scoped + """
            SELECT s.name,s.kind,s.enabled,s.model_version AS version, s.resource_id AS resource, p.observed_at AS observed,
                   p.anomaly, p.score, p.prediction->>'model_version' AS model,
                   (p.prediction->>'threshold')::float AS threshold,
                   (SELECT string_agg(value, ',') FROM jsonb_array_elements_text(
                       NULLIF(p.prediction->'problems','null'::jsonb))) AS signals,
                   (p.prediction->>'cpu')::float AS cpu, (p.prediction->>'memory')::float AS memory,
                   (p.prediction->>'latency_ms')::float AS latency, (p.prediction->>'error_rate')::float AS errors,
                   (p.prediction->>'requests_per_second')::float AS traffic
            FROM scoped s LEFT JOIN LATERAL (
              SELECT * FROM monitoring_windows WHERE tenant_id=s.tenant_id AND source_id=s.id
              ORDER BY observed_at DESC LIMIT 1
            ) p ON true ORDER BY s.resource_id
            """).param("tenant",tenant).param("scope",scope).query().listOfRows();
        var series = db.sql(scoped + """
            SELECT floor(extract(epoch from w.observed_at)/:seconds)::bigint * :seconds * 1000 AS time,
              avg(1 - (prediction->>'error_rate')::float) FILTER (WHERE s.kind='http') AS availability,
              avg((prediction->>'cpu')::float) AS cpu, avg((prediction->>'memory')::float) AS memory,
              avg((prediction->>'latency_ms')::float) AS latency, avg((prediction->>'error_rate')::float) AS errors,
              avg((prediction->>'requests_per_second')::float) AS traffic, avg(score) AS score,
              count(*) FILTER (WHERE anomaly) AS anomalies, count(score) AS samples
            FROM monitoring_windows w JOIN scoped s ON s.tenant_id=w.tenant_id AND s.id=w.source_id
            WHERE w.tenant_id=:tenant AND w.observed_at BETWEEN now()-make_interval(hours=>:hours) AND now()
              AND (:resource='' OR s.resource_id=:resource) GROUP BY 1 ORDER BY 1
            """).param("tenant",tenant).param("scope",scope).param("hours",hours).param("seconds",hours*30)
                .param("resource",resource).query().listOfRows();
        return Map.of("scope",scope,"services",services,"series",series);
    }

    @Override
    public String revision(UUID tenant) {
        return db.sql("""
            SELECT concat((SELECT max(id) FROM audit_logs WHERE tenant_id=?), '-',
                (SELECT max(observed_at) FROM prediction_windows WHERE tenant_id=?), (SELECT max(observed_at) FROM partial_windows WHERE tenant_id=?))
            """).params(tenant,tenant,tenant).query(String.class).single();
    }
}
