package io.sentinelops.incident;

import java.util.stream.Stream;
import org.apache.kafka.clients.admin.NewTopic;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.kafka.core.KafkaAdmin;

@TestConfiguration(proxyBeanMethods = false)
class TestTopics {
    @Bean
    KafkaAdmin.NewTopics integrationTopics() {
        return new KafkaAdmin.NewTopics(Stream.of("ai.prediction.v1", "telemetry.window.v1", "ai.score.v1", "incident.changed.v1",
                "rca.result.v1", "incident.dlq", "source.created.v1")
                .map(name -> new NewTopic(name, 3, (short) 1)).toArray(NewTopic[]::new));
    }
}
