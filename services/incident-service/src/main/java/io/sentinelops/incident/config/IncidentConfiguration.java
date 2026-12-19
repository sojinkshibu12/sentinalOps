package io.sentinelops.incident.config;

import io.sentinelops.incident.application.TransitionIncident;
import io.sentinelops.incident.controller.IncidentController;
import io.sentinelops.incident.infrastructure.InMemoryIncidentRepository;
import io.sentinelops.incident.repository.IncidentRepository;
import java.time.Clock;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration(proxyBeanMethods = false)
class IncidentConfiguration {
    @Bean
    Clock clock() {
        return Clock.systemUTC();
    }

    @Bean
    IncidentRepository incidentRepository() {
        return new InMemoryIncidentRepository();
    }

    @Bean
    TransitionIncident transitionIncident(IncidentRepository repository, Clock clock) {
        return new TransitionIncident(repository, clock);
    }

    @Bean
    IncidentController incidentController(TransitionIncident transition) {
        return new IncidentController(transition);
    }
}
