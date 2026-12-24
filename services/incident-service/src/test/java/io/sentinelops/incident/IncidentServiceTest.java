package io.sentinelops.incident;

import java.nio.file.Files;
import java.nio.file.Path;
import java.net.URI;
import java.net.http.*;

import java.util.*;
import java.util.concurrent.*;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.simple.JdbcClient;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

import static org.junit.jupiter.api.Assertions.*;

@EnabledIfEnvironmentVariable(named = "INCIDENT_INTEGRATION", matches = "true")
@org.springframework.context.annotation.Import(TestTopics.class)
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class IncidentServiceTest {
    private final HttpClient http = HttpClient.newHttpClient();
    private final ObjectMapper json = new ObjectMapper();
    private final UUID tenant = UUID.fromString("00000000-0000-4000-8000-000000000001");
    private final UUID other = UUID.fromString("00000000-0000-4000-8000-000000000002");
    private final JdbcClient db;
    private final String base;
    private final String admin;
    private final String engineer;
    private final String viewer;
    private final String labAdmin;
    private final String labEngineer;

    IncidentServiceTest(@Value("${local.server.port}") int port,
                        @Value("${INCIDENT_TOKENS}") Path tokens,
                        @org.springframework.beans.factory.annotation.Autowired JdbcClient db) throws Exception {
        this.db = db;
        base = "http://127.0.0.1:" + port + "/api/v1";
        admin = Files.readString(tokens.resolve("sentinelops-admin"));
        engineer = Files.readString(tokens.resolve("sentinelops-engineer"));
        viewer = Files.readString(tokens.resolve("sentinelops-viewer"));
        labAdmin = Files.readString(tokens.resolve("sentinelops-lab-admin"));
        labEngineer = Files.readString(tokens.resolve("sentinelops-lab-engineer"));
        db.sql("INSERT INTO tenants(id,name) VALUES (?, 'one'), (?, 'two') ON CONFLICT DO NOTHING")
                .params(tenant, other).update();
    }

    private HttpResponse<String> request(String path, String token, String body) throws Exception {
        var builder = HttpRequest.newBuilder(URI.create(base + path));
        if (token != null) builder.header("Authorization", "Bearer " + token);
        if (body != null) builder.header("Content-Type", "application/json").POST(HttpRequest.BodyPublishers.ofString(body));
        return http.send(builder.build(), HttpResponse.BodyHandlers.ofString());
    }

    private JsonNode call(int expected, String path, String token, String body) throws Exception {
        var result = request(path, token, body);
        assertEquals(expected, result.statusCode(), result.body());
        return result.body().isBlank() ? null : json.readTree(result.body());
    }

    private UUID source(String resource) throws Exception {
        String body = "{\"resourceId\":\"" + resource + "\",\"name\":\"Checkout\"}";
        return UUID.fromString(call(201, "/sources", admin, body).get("sourceId").asString());
    }

    @Test
    void externalProjectsAreAtomicAndScoped() throws Exception {
        String path="/monitors/projects";
        String body="""
            {"source":{"resourceId":"shop-live","name":"Storefront"},"kind":"http","url":"https://store.example.com/health"}
            """;
        call(403,path,viewer,body);
        call(400,path,admin,body.replace("https:","http:"));
        call(400,path,admin,body.replace("store.example.com","127.0.0.1"));
        call(400,path,admin,body.replace("store.example.com","store.example.com:8080"));
        UUID id=UUID.fromString(call(201,path,admin,body).get("sourceId").asString());
        call(409,path,admin,body);
        UUID local=source("local-only");
        for(UUID source:List.of(local,id)) {
            db.sql("""
              INSERT INTO prediction_windows VALUES (?, ?, gen_random_uuid(), now()-interval '5 seconds',
                false,0.1,'{"latency_ms":77,"error_rate":0}')
              """).params(tenant,source).update();
        }
        String route="/monitoring?scope=projects";
        var result=call(200,route,viewer,null);
        assertTrue(result.get("services").toString().contains("shop-live"));
        assertFalse(result.get("services").toString().contains("local-only"));
        assertTrue(call(200,route+"&resource=local-only",viewer,null).get("series").isEmpty());
        assertEquals(1.0,call(200,route+"&resource=shop-live",viewer,null).at("/series/0/availability").asDouble());
        assertTrue(call(200,route,labEngineer,null).get("services").isEmpty());
    }

    @Test
    void monitorControlIsTenantAndOriginScoped() throws Exception {
        UUID id = source("custom-endpoint");
        String body = """
                {"sourceId":"%s","url":"http://127.0.0.1:8000/health","kind":"http"}
                """.formatted(id);
        call(403,"/monitors",viewer,null);
        call(403,"/monitors",engineer,body);
        call(400,"/monitors",admin,body.replace("8000","9000"));
        call(400,"/monitors",admin,body.replace("/health","/health?token=secret"));
        call(409,"/monitors",labAdmin,body);
        call(200,"/monitors",admin,body);
        call(409,"/monitors",admin,body);
        String path = "/monitors/"+id+"/";
        call(404,path+"pause",labAdmin,"{}");
        call(200,path+"pause",admin,"{}");
        assertFalse(call(200,"/monitors",admin,null).get("items").get(0).get("enabled").asBoolean());
        call(200,path+"resume",admin,"{}");
        call(200,path+"train",admin,"{}");
        assertTrue(call(200,"/monitors",admin,null).get("items").get(0).get("requested").asBoolean());
        assertEquals(0,call(200,"/monitors",labAdmin,null).get("items").size());
    }

    private UUID open(UUID source, String rule) {
        UUID id = UUID.randomUUID();
        db.sql("""
                INSERT INTO incidents (id,tenant_id,source_id,rule_id,explanation,guidance,opened_at)
                VALUES (?,?,?,?,'CPU high','{"steps":["Check traffic"]}','2026-01-01T00:00:00Z')
                """).params(id, tenant, source, rule).update();
        db.sql("INSERT INTO audit_logs(tenant_id,incident_id,actor,action,version) VALUES (?,?,'system','OPENED',1)")
                .params(tenant, id).update();
        db.sql("INSERT INTO incident_evidence VALUES (?,?,gen_random_uuid(),'{\"threshold\":90}',now())")
                .params(tenant, id).update();
        return id;
    }

    @Test
    void feedbackRequiresAttachedRecommendationAndEngineer() throws Exception {
        UUID id = open(source("feedback-test"),"persistent-anomaly");
        db.sql("""
                UPDATE incidents SET guidance='{"recommendations":[{"problem":"high-memory"}]}'
                WHERE id=?
                """).param(id).update();
        String path="/incidents/"+id;
        String vote = "{\"expectedVersion\":1,\"problem\":\"high-memory\",\"helpful\":false}";
        call(403,path+"/feedback",viewer,vote);
        call(404,path+"/feedback",labEngineer,vote);
        call(400,path+"/feedback",engineer,vote.replace("high-memory","high-cpu"));
        call(200,path+"/feedback",engineer,vote);
        call(409,path+"/feedback",engineer,vote);
        var history = call(200,path,viewer,null).get("history").get(1);
        assertEquals("high-memory",history.get("problem").asString());
        assertFalse(history.get("helpful").asBoolean());
        call(200,path+"/ack",engineer,"{\"expectedVersion\":2}");
        call(200,path+"/resolve",engineer,"{\"expectedVersion\":3,\"note\":\"Verified recovery\"}");
    }

    @Test
    void monitoringRespectsTenantAndRole() throws Exception {
        UUID id = source("monitor-test");
        db.sql("""
            INSERT INTO prediction_windows VALUES (?, ?, gen_random_uuid(), now()-interval '5 seconds',
                true,0.75,'{"cpu":0.43,"memory":0.5,"latency_ms":66,"error_rate":0.12,"threshold":0.6,"problems":["high-error-rate"]}')
            """).params(tenant,id).update();
        String route="/monitoring?resource=monitor-test&hours=1";
        var services=call(200,route,viewer,null).get("services");
        var latest=services.valueStream().filter(s -> "monitor-test".equals(s.get("resource").asString())).findFirst().orElseThrow();
        assertEquals("high-error-rate", latest.get("signals").asString());
        assertEquals(0.6, latest.get("threshold").asDouble(),0.001);
        call(401,route,null,null);
        call(403,route,admin,null);
        call(400,"/monitoring?hours=100",viewer,null);
        assertTrue(call(200,route,labEngineer,null).get("series").isEmpty());
        assertEquals(0.43,call(200,route,viewer,null).at("/series/0/cpu").asDouble(),0.001);
        var stream = HttpRequest.newBuilder(URI.create(base+"/events"))
                .header("Authorization","Bearer "+engineer).build();
        var events = http.send(stream,HttpResponse.BodyHandlers.ofLines());
        assertEquals(200,events.statusCode());
        try (var lines=events.body()) {
            assertTrue(lines.findFirst().orElseThrow().contains("revision"));
        }
    }

    @Test
    void requiresAuthenticationOnEveryRoute() throws Exception {
        String path = "/incidents/" + UUID.randomUUID();
        for (String route : List.of("/incidents", path, "/sources", "/dashboard")) {
            call(401, route, null, null);
        }
        for (String route : List.of("/sources", path + "/ack", path + "/resolve")) {
            call(401, route, null, "{}");
        }
        call(401, "/incidents", viewer.substring(0, viewer.lastIndexOf('.') + 1) + "AAAA", null);
    }

    @Test
    void sourcesRespectIdentityRolesValidationAndPagination() throws Exception {
        String body = "{\"name\":\"Checkout\",\"resourceId\":\"payments-01\"}";
        assertEquals("UNAUTHORIZED", call(401, "/sources", null, null).get("code").asString());
        call(401, "/sources", "invalid", null);
        call(400, "/sources", admin, "{\"name\":\"A\",\"resourceId\":\"a\",\"tenantId\":\"other\"}");
        call(403, "/sources", viewer, body);
        call(403, "/sources", engineer, body);
        call(403, "/sources", viewer, null);
        call(403, "/incidents", admin, null);
        call(400, "/sources", admin, "{}");
        call(400, "/sources?limit=0", admin, null);
        call(400, "/sources?cursor=bad", admin, null);
        source("payments-01");
        call(409, "/sources", admin, body);
        call(201, "/sources", labAdmin, body);
        source("payments-02");
        var page = call(200, "/sources?limit=1", admin, null);
        var last = call(200, "/sources?limit=1&cursor=" + page.get("nextCursor").asString(), admin, null);
        assertNotEquals(page.get("items").get(0), last.get("items").get(0));
        assertEquals(1, last.get("items").size());
        assertEquals(1, call(200, "/sources", labAdmin, null).get("items").size());
    }

    @Test
    void tiedTimestampsAndConcurrentResponders() throws Exception {
        UUID source = source("checkout-01");
        UUID incident = open(source, "cpu-high");
        String path = "/incidents/" + incident;
        open(source, "disk-high");
        String filter = "/incidents?limit=1&resourceId=checkout-01";
        var first = call(200, filter, viewer, null);
        var last = call(200, filter + "&cursor=" + first.get("nextCursor").asString(), viewer, null);
        assertNotEquals(first.get("items").get(0), last.get("items").get(0));
        assertFalse(last.has("nextCursor"));
        assertEquals(0, call(200, "/incidents", labEngineer, null).get("items").size());
        assertEquals(0, call(200, "/dashboard", labEngineer, null).get("open").asInt());
        assertTrue(call(200, "/dashboard", viewer, null).get("open").asInt() >= 2);
        call(404, path, labEngineer, null);
        call(403, path + "/resolve", viewer, "{\"expectedVersion\":2,\"note\":\"Invalid\"}");
        call(403, path + "/ack", admin, "{\"expectedVersion\":1}");
        String ack = "{\"expectedVersion\":1}";
        call(404, path + "/ack", labEngineer, ack);
        call(403, path + "/ack", viewer, ack);
        call(400, path + "/ack", engineer, "{\"expectedVersion\":1.5}");
        call(409, path + "/resolve", engineer, "{\"expectedVersion\":1,\"note\":\"Skipped\"}");
        try (var pool = Executors.newVirtualThreadPerTaskExecutor()) {
            Callable<Integer> race = () -> request(path + "/ack", engineer, ack).statusCode();
            var a = pool.submit(race);
            var b = pool.submit(race);
            assertEquals(List.of(200, 409), java.util.stream.Stream.of(a.get(), b.get()).sorted().toList());
        }
        call(400, path + "/resolve", engineer, "{\"expectedVersion\":2}");
        call(409, path + "/resolve", engineer, "{\"expectedVersion\":1,\"note\":\"Stale\"}");
        call(200, path + "/resolve", engineer, "{\"expectedVersion\":2,\"note\":\"Recovered\"}");
        var report = call(200, path, viewer, null);
        assertEquals(3, report.get("version").asInt());
        assertEquals("RESOLVED", report.get("status").asString());
        assertEquals(90, report.at("/evidence/0/threshold").asInt());
        assertEquals(db.sql("SELECT actor FROM audit_logs WHERE tenant_id=? AND incident_id=? AND action='ACKNOWLEDGED'")
                .params(tenant,incident).query(String.class).single(), report.at("/history/2/actor").asString());
        assertEquals("Recovered", report.at("/history/2/note").asString());
        assertEquals(1, call(200, "/incidents?status=OPEN&resourceId=checkout-01", viewer, null).get("items").size());
        assertEquals(2, db.sql("SELECT count(*) FROM outbox_events WHERE tenant_id=? AND aggregate_id=? AND event_type LIKE 'incident.%'").params(tenant,incident).query(Integer.class).single());
    }

    @Test
    void deduplicatesPerTenantAndConsumer() {
        UUID event = UUID.randomUUID();
        String sql = "INSERT INTO processed_events(tenant_id,consumer,event_id) VALUES (?,?,?) ON CONFLICT DO NOTHING";
        assertEquals(1, db.sql(sql).params(tenant, "incidents-v1", event).update());
        assertEquals(0, db.sql(sql).params(tenant, "incidents-v1", event).update());
        assertEquals(1, db.sql(sql).params(tenant, "another-consumer", event).update());
        assertEquals(1, db.sql(sql).params(other, "incidents-v1", event).update());
    }

    @Test
    void lateWriteFailureRollsBackStateAndAudit() throws Exception {
        UUID id = open(source("rollback"), "cpu-high");
        db.sql("ALTER TABLE outbox_events ADD CONSTRAINT fail_test CHECK (aggregate_id <> '" + id + "')").update();
        try {
            call(500, "/incidents/" + id + "/ack", engineer, "{\"expectedVersion\":1}");
            var report = call(200, "/incidents/" + id, viewer, null);
            assertEquals(1, report.get("version").asInt());
            assertEquals(1, report.get("history").size());
        } finally {
            db.sql("ALTER TABLE outbox_events DROP CONSTRAINT fail_test").update();
        }
    }
}
