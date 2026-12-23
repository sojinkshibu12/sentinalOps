package io.sentinelops.incident.infrastructure.kafka;

import io.sentinelops.incident.domain.CpuWindow;
import io.sentinelops.incident.domain.Incident;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Component;
import tools.jackson.databind.ObjectMapper;

@Component
class EventConsumers {
    static final String WINDOWS = "window-scoring-v1";
    static final String SCORES = "incident-scoring-v1";
    static final String CHANGES = "rca-analysis-v1";
    static final String RESULTS = "incident-rca-v1";

    private final ObjectMapper json;
    private final IncidentPipeline pipeline;

    EventConsumers(ObjectMapper json, IncidentPipeline pipeline) {
        this.json = json;
        this.pipeline = pipeline;
    }

    @KafkaListener(topics = "telemetry.window.v1", groupId = WINDOWS)
    public void window(ConsumerRecord<String, byte[]> record) {
        var event = decode(record);
        pipeline.window(event, trace(record), json.treeToValue(event.payload(), CpuWindow.class));
    }

    @KafkaListener(topics = "ai.score.v1", groupId = SCORES)
    public void score(ConsumerRecord<String, byte[]> record) {
        var event = decode(record);
        pipeline.score(event, trace(record), json.treeToValue(event.payload(), Score.class));
    }

    @KafkaListener(topics = "incident.changed.v1", groupId = CHANGES)
    public void change(ConsumerRecord<String, byte[]> record) {
        var event = decode(record);
        pipeline.change(event, trace(record), json.treeToValue(event.payload(), Incident.class));
    }

    @KafkaListener(topics = "rca.result.v1", groupId = RESULTS)
    public void result(ConsumerRecord<String, byte[]> record) {
        var event = decode(record);
        pipeline.result(event, trace(record), json.treeToValue(event.payload(), Result.class));
    }

    private Event decode(ConsumerRecord<String, byte[]> record) {
        if (record.value() == null) throw new IllegalArgumentException("Tombstone");
        Event event = json.readValue(record.value(), Event.class);
        if (event == null || !event.key().equals(record.key())) throw new IllegalArgumentException("Invalid event key");
        String topic = event.type().equals("telemetry.window.v1") ? event.type() : event.topic();
        if (!record.topic().equals(topic)) throw new IllegalArgumentException("Wrong event type");
        return event;
    }

    static UUID trace(ConsumerRecord<String, byte[]> record) {
        var header = record.headers().lastHeader("traceId");
        if (header == null || header.value() == null || header.value().length != 36) {
            throw new IllegalArgumentException("Missing traceId");
        }
        return UUID.fromString(new String(header.value(), StandardCharsets.UTF_8));
    }

    record Score(CpuWindow window, Integer score) {
        Score {
            if (window == null || score == null || score != window.score()) {
                throw new IllegalArgumentException("Inconsistent score");
            }
        }
    }

    record Result(Integer basisVersion, String hypothesis, tools.jackson.databind.JsonNode ranking) {
        Result {
            if (basisVersion == null || basisVersion < 1 || hypothesis == null
                    || hypothesis.isBlank() || hypothesis.length() > 2000) {
                throw new IllegalArgumentException("Invalid RCA result");
            }
        }
    }
}
