package io.sentinelops.incident.config;

import io.sentinelops.incident.infrastructure.kafka.BrokerPublisher;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.kafka.listener.DefaultErrorHandler;
import org.springframework.transaction.CannotCreateTransactionException;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.util.backoff.FixedBackOff;
import org.springframework.kafka.support.ExponentialBackOffWithMaxRetries;
import tools.jackson.core.JacksonException;

@Configuration(proxyBeanMethods = false)
@EnableScheduling
class KafkaConfiguration {
    @Bean
    DefaultErrorHandler kafkaErrorHandler(BrokerPublisher publisher) {
        var backoff = new ExponentialBackOffWithMaxRetries(2);
        backoff.setInitialInterval(1000);
        backoff.setMultiplier(2);
        var handler = new DefaultErrorHandler(publisher::quarantine, backoff);
        handler.addNotRetryableExceptions(IllegalArgumentException.class, JacksonException.class);
        handler.setBackOffFunction((record, failure) -> {
            for (Throwable cause = failure; cause != null; cause = cause.getCause()) {
                if (cause instanceof CannotCreateTransactionException
                        || cause instanceof DataAccessResourceFailureException) {
                    return new FixedBackOff(5000, FixedBackOff.UNLIMITED_ATTEMPTS);
                }
            }
            return null; // Use the bounded policy for individual event failures.
        });
        return handler;
    }
}
