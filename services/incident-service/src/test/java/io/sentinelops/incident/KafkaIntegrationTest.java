package io.sentinelops.incident;

import io.sentinelops.incident.domain.CpuWindow;
import io.sentinelops.incident.infrastructure.kafka.*;
import org.springframework.transaction.support.TransactionTemplate;
import static org.mockito.Mockito.*;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.*;
import java.util.concurrent.TimeUnit;
import java.util.stream.IntStream;
import org.apache.kafka.clients.consumer.*;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.serialization.ByteArrayDeserializer;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.kafka.core.KafkaTemplate;
import tools.jackson.databind.ObjectMapper;

import static org.awaitility.Awaitility.await;
import static org.junit.jupiter.api.Assertions.*;

@EnabledIfEnvironmentVariable(named = "INCIDENT_INTEGRATION", matches = "true")
@Import(TestTopics.class)
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class KafkaIntegrationTest {
    private final UUID tenant = UUID.randomUUID();
    private final UUID source = UUID.randomUUID();
    private final UUID trace = UUID.randomUUID();
    private final JdbcClient db;
    private final KafkaTemplate<String, byte[]> kafka;
    private final ObjectMapper json;

    @Autowired
    KafkaIntegrationTest(JdbcClient db, KafkaTemplate<String, byte[]> kafka, ObjectMapper json) {
        this.db = db;
        this.kafka = kafka;
        this.json = json;
        db.sql("INSERT INTO tenants(id,name) VALUES (?, 'Pipeline')").param(tenant).update();
    }

    private void register() {
        db.sql("INSERT INTO sources(id,tenant_id,name,resource_id) VALUES (?,?,'Checkout','checkout-01')")
                .params(source, tenant).update();
    }

    private byte[] window(int cpu) {
        var samples = IntStream.range(0, 3).mapToObj(i -> new CpuWindow.Sample(UUID.randomUUID(),
                "checkout-01", Instant.EPOCH.plusSeconds(i * 60L), "cpu_percent", BigDecimal.valueOf(cpu))).toList();
        return json.writeValueAsBytes(new Event(UUID.randomUUID(), tenant, source, "telemetry.window.v1",
                Instant.now(), json.valueToTree(new CpuWindow(samples))));
    }

    private void send(byte[] value) throws Exception {
        var record = new ProducerRecord<>("telemetry.window.v1", tenant + ":" + source, value);
        record.headers().add("traceId", trace.toString().getBytes(StandardCharsets.UTF_8));
        kafka.send(record).get(15, TimeUnit.SECONDS);
    }

    private int count(String table) {
        return db.sql("SELECT count(*) FROM " + table + " WHERE tenant_id = ?")
                .param(tenant).query(Integer.class).single();
    }

    @Test
    void failedDeliveryBlocksOnlyItsOwnKey(@Autowired TransactionTemplate tx, @Autowired OutboxWriter writer) {
        // Keep the fixtures invisible to the background relay until this test rolls back.
        tx.executeWithoutResult(status -> {
            status.setRollbackOnly();
            var publisher = mock(BrokerPublisher.class);
            var relay = new OutboxRelay(db, tx, publisher, json);
            UUID unrelated = UUID.randomUUID();
            writer.enqueue(tenant, source, trace, "source.created.v1", Map.of("position", 1));
            writer.enqueue(tenant, source, trace, "source.created.v1", Map.of("position", 2));
            writer.enqueue(tenant, unrelated, trace, "source.created.v1", Map.of("position", 3));
            var attempts = new ArrayList<Integer>();
            doAnswer(call -> {
                Event event = call.getArgument(0);
                if (tenant.equals(event.tenantId())) {
                    attempts.add(event.payload().get("position").asInt());
                    if (attempts.size() == 1) throw new IllegalStateException("Broker unavailable");
                }
                return null;
            }).when(publisher).publish(any(), any());
            relay.drain();
            assertEquals(1, db.sql("""
                    SELECT count(*) FROM outbox_events WHERE tenant_id=? AND attempts=1 AND published_at IS NULL
                    """).param(tenant).query(Integer.class).single());
            db.sql("UPDATE outbox_events SET available_at=now()+interval '1 hour' WHERE tenant_id=? AND attempts=1")
                    .param(tenant).update();
            relay.drain();
            assertEquals(List.of(1, 3), attempts);
            db.sql("UPDATE outbox_events SET available_at=now() WHERE tenant_id=?").param(tenant).update();
            relay.drain();
            assertEquals(List.of(1, 3, 1, 2), attempts);
        });
    }

    @Test
    void redeliveryAndOutboxReplayHaveOneEffect() throws Exception {
        register();
        byte[] hot = window(92);
        send(hot);
        send(hot);
        send(window(20));
        await().atMost(Duration.ofSeconds(45)).untilAsserted(() -> {
            assertEquals(2, count("incident_evidence"));
            assertEquals(7, count("processed_events")); // two windows, two scores, two changes, one result
            assertEquals(5, count("outbox_events"));
            assertEquals(5, db.sql("""
                    SELECT count(*) FROM outbox_events WHERE tenant_id=? AND trace_id=? AND published_at IS NOT NULL
                    """).params(tenant, trace).query(Integer.class).single());
        });
        // Recreate the crash window between broker acknowledgment and marking the row published.
        db.sql("UPDATE outbox_events SET published_at=NULL WHERE tenant_id=? AND event_type='ai.score.v1'")
                .param(tenant).update();
        send(window(95));
        await().atMost(Duration.ofSeconds(30)).untilAsserted(() -> {
            assertEquals(10, count("processed_events"));
            assertEquals(1, count("incidents"));
            assertEquals(3, count("incident_evidence"));
            assertEquals(3, count("audit_logs"));
            assertEquals(3, db.sql("SELECT version FROM incidents WHERE tenant_id=?")
                    .param(tenant).query(Integer.class).single());
        });
    }

    @Test
    void missingSourceRollsBackClaimAndRetriesThenQuarantines() throws Exception {
        byte[] orphan = window(96);
        long start = System.nanoTime();
        send(orphan);
        try (var reader = new KafkaConsumer<String, byte[]>(Map.of(
                ConsumerConfig.BOOTSTRAP_SERVERS_CONFIG, System.getenv("KAFKA_BOOTSTRAP_SERVERS"),
                ConsumerConfig.GROUP_ID_CONFIG, "verify-" + tenant,
                ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest"),
                new StringDeserializer(), new ByteArrayDeserializer())) {
            reader.subscribe(List.of("incident.dlq"));
            var record = receive(reader);
            assertTrue(System.nanoTime() - start >= Duration.ofSeconds(2).toNanos());
            assertArrayEquals(orphan, record.value());
            assertEquals("telemetry.window.v1", header(record, "sourceTopic"));
            assertEquals(trace.toString(), header(record, "traceId"));
            assertEquals("IllegalStateException", header(record, "failure"));
            assertEquals(0, count("processed_events"));
            byte[] invalid = "{".getBytes(StandardCharsets.UTF_8);
            send(invalid);
            assertArrayEquals(invalid, receive(reader).value());
        }
        register();
        send(orphan);
        await().atMost(Duration.ofSeconds(30)).until(() -> count("incidents") == 1);
    }

    private void predict(UUID sourceId, String resource, Instant time, boolean anomaly,
                         boolean missing, String mode) throws Exception {
        var body = new HashMap<String,Object>();
        body.put("tenant_id",tenant);
        body.put("event_id",UUID.randomUUID());
        body.put("observed_at",time);
        body.put("source",resource);
        body.put("anomaly",anomaly);
        body.put("score",anomaly ? 0.81 : 0.2);
        body.put("threshold",0.52);
        body.put("model_version","v1");
        body.put("mode",mode);
        body.put("missing_data",missing);
        body.put("history_size",3);
        body.put("problems",List.of("high-error-rate"));
        body.put("error_rate",0.55);
        var record = new ProducerRecord<>("ai.prediction.v1",tenant+":"+sourceId,json.writeValueAsBytes(body));
        record.headers().add("traceId",trace.toString().getBytes(StandardCharsets.UTF_8));
        kafka.send(record).get(10,TimeUnit.SECONDS);
        kafka.send(record).get(10,TimeUnit.SECONDS);
    }

    @Test
    void persistentPredictionAndDependencyEvidence() throws Exception {
        UUID dependency = UUID.randomUUID();
        db.sql("INSERT INTO sources(id,tenant_id,name,resource_id) VALUES (?,?,'API','frontend'),(?,?,'DB','postgresql')")
                .params(source,tenant,dependency,tenant).update();
        Instant t = Instant.now().minusSeconds(200);
        predict(dependency,"postgresql",t,true,false,"active");
        await().atMost(Duration.ofSeconds(30)).until(() -> count("prediction_windows")==1);
        predict(source,"frontend",t,true,false,"shadow");
        predict(source,"frontend",t.plusSeconds(10),true,true,"active");
        predict(source,"frontend",t.plusSeconds(30),true,false,"active");
        predict(source,"frontend",t.plusSeconds(60),false,false,"active");
        await().atMost(Duration.ofSeconds(20)).until(() -> count("prediction_windows")==3);
        assertEquals(0,count("incidents"));
        predict(source,"frontend",t.plusSeconds(90),true,false,"active");
        predict(source,"frontend",t.plusSeconds(120),true,false,"active");
        predict(source,"frontend",t.plusSeconds(15),true,false,"active");
        await().atMost(Duration.ofSeconds(35)).untilAsserted(() -> {
            assertEquals(5,count("prediction_windows"));
            assertEquals(1,count("partial_windows"));
            assertEquals(1,count("incidents"));
            assertEquals(2,count("incident_evidence"));
            assertEquals("CRITICAL",db.sql("SELECT severity FROM incidents WHERE tenant_id=?")
                    .param(tenant).query(String.class).single());
            assertEquals("postgresql",db.sql("""
                    SELECT finding#>>'{ranking,0,source}' FROM incident_evidence
                    WHERE tenant_id=? AND finding->>'type'='rca.result.v1'
                    """).param(tenant).query(String.class).single());
        });
    }

    private ConsumerRecord<String, byte[]> receive(KafkaConsumer<String, byte[]> reader) {
        long deadline = System.nanoTime() + Duration.ofSeconds(30).toNanos();
        while (System.nanoTime() < deadline) {
            for (var record : reader.poll(Duration.ofMillis(500))) {
                if ((tenant + ":" + source).equals(record.key())) return record;
            }
        }
        throw new AssertionError("No matching DLQ record");
    }

    private String header(ConsumerRecord<?, ?> record, String name) {
        return new String(record.headers().lastHeader(name).value(), StandardCharsets.UTF_8);
    }
}
