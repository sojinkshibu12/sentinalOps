package io.sentinelops.incident;

import io.sentinelops.incident.controller.IncidentController;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.ApplicationContext;

import static org.junit.jupiter.api.Assertions.assertNotNull;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE)
class IncidentServiceTest {
    @Test
    void wiresTheController(ApplicationContext context) {
        assertNotNull(context.getBean(IncidentController.class));
    }
}
