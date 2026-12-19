package io.sentinelops.incident.config;

import io.sentinelops.incident.application.IncidentManagement;
import io.sentinelops.incident.repository.IncidentRepository;
import io.sentinelops.incident.repository.SourceRepository;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration(proxyBeanMethods = false)
class IncidentConfiguration {
    @Bean
    IncidentManagement management(IncidentRepository incidents, SourceRepository sources) {
        return new IncidentManagement(incidents, sources);
    }
}
