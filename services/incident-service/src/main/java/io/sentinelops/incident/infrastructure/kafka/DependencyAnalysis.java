package io.sentinelops.incident.infrastructure.kafka;

import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.util.*;
import java.io.IOException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Component;
import tools.jackson.databind.ObjectMapper;

@Component
class DependencyAnalysis {
    private final JdbcClient db;
    private final ObjectMapper json;
    private final URI endpoint;
    private final HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofMillis(400)).build();
    private int failures;
    private long retryAfter;

    DependencyAnalysis(JdbcClient db, ObjectMapper json, @Value("${RCA_URL:http://127.0.0.1:8001}/analyze") URI endpoint) {
        this.db=db;
        this.json=json;
        this.endpoint=endpoint;
    }

    // One serial incident-change listener. Bound calls and open the circuit after three failures.
    synchronized EventConsumers.Result analyze(UUID tenant, UUID incident, String source, int version) {
        var fallback = new EventConsumers.Result(version,
                "Dependency analysis unavailable. Inspect local evidence and downstream timing before attributing cause.",null);
        if (System.currentTimeMillis() < retryAfter) return fallback;
        var anomalies = db.sql("""
                SELECT DISTINCT ON (s.resource_id) s.resource_id,w.observed_at,w.score
                FROM prediction_windows w JOIN sources s ON (s.tenant_id,s.id)=(w.tenant_id,w.source_id)
                JOIN incident_evidence e ON e.tenant_id=w.tenant_id AND e.incident_id=?
                JOIN prediction_windows anchor ON anchor.tenant_id=e.tenant_id AND anchor.event_id=e.finding_id
                WHERE w.tenant_id=? AND w.anomaly AND w.observed_at BETWEEN
                  anchor.observed_at-interval '5 minutes' AND anchor.observed_at
                ORDER BY s.resource_id,w.observed_at LIMIT 500
                """).params(incident,tenant).query((rs,n) -> Map.of("source",rs.getString(1),
                    "observed_at",rs.getTimestamp(2).toInstant().toString(),"score",rs.getDouble(3))).list();
        var request = HttpRequest.newBuilder(endpoint).timeout(Duration.ofSeconds(1))
                .header("Content-Type","application/json")
                .POST(HttpRequest.BodyPublishers.ofByteArray(json.writeValueAsBytes(
                        Map.of("source",source,"anomalies",anomalies)))).build();
        try {
            var response = client.send(request,HttpResponse.BodyHandlers.ofByteArray());
            if (response.statusCode()!=200) throw new IOException("RCA status "+response.statusCode());
            var body = json.readTree(response.body());
            if (!body.path("ranking").isArray() || body.path("ranking").isEmpty())
                throw new IOException("Missing ranking");
            var result = new EventConsumers.Result(version,body.get("hypothesis").asString(),body.get("ranking"));
            failures=0;
            return result;
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException(interrupted);
        } catch (IOException | RuntimeException failure) {
            if (++failures>=3) {
                retryAfter=System.currentTimeMillis()+30000;
                return fallback;
            }
            throw new IllegalStateException("Retry dependency analysis",failure);
        }
    }
}
