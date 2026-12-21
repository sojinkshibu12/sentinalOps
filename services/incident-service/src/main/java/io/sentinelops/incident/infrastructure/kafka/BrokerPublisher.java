package io.sentinelops.incident.infrastructure.kafka;

import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.ExecutionException;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Component;
import tools.jackson.databind.ObjectMapper;

@Component
public class BrokerPublisher {
    private final KafkaTemplate<String, byte[]> kafka;
    private final ObjectMapper json;

    BrokerPublisher(KafkaTemplate<String, byte[]> kafka, ObjectMapper json) {
        this.kafka = kafka;
        this.json = json;
    }

    public void publish(Event event, UUID traceId) {
        var record = new ProducerRecord<>(event.topic(), event.key(), json.writeValueAsBytes(event));
        record.headers().add("traceId", bytes(traceId));
        send(record);
    }

    public void quarantine(ConsumerRecord<?, ?> original, Exception failure) {
        var record = new ProducerRecord<String, byte[]>("incident.dlq", (String) original.key(),
                (byte[]) original.value());
        var headers = record.headers();
        headers.add("sourceTopic", bytes(original.topic()));
        headers.add("sourcePartition", bytes(original.partition()));
        headers.add("sourceOffset", bytes(original.offset()));
        Throwable cause = failure;
        while (cause.getCause() != null) cause = cause.getCause();
        headers.add("failure", bytes(cause.getClass().getSimpleName()));
        var trace = original.headers().lastHeader("traceId");
        if (trace != null) headers.add(trace);
        // A failed DLQ send must escape the recoverer so the input offset stays pending.
        send(record);
    }

    private byte[] bytes(Object value) {
        return value.toString().getBytes(StandardCharsets.UTF_8);
    }

    private void send(ProducerRecord<String, byte[]> record) {
        try {
            kafka.send(record).get();
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("Interrupted Kafka send", ex);
        } catch (ExecutionException ex) {
            throw new IllegalStateException("Kafka delivery failed", ex.getCause());
        }
    }
}
