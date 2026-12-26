package io.sentinelops.incident;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import org.flywaydb.core.Flyway;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class IncidentServiceApplication {
    public static void main(String[] args) throws IOException {
        if (args.length == 1 && "--migrate".equals(args[0])) {
            String password = Files.readString(Path.of("/run/secrets/spring.datasource.password")).strip();
            Flyway.configure()
                    .dataSource(System.getenv("INCIDENT_DB_URL"), "incident_app", password)
                    .defaultSchema("incident")
                    .createSchemas(false)
                    .locations("classpath:db/migration", "classpath:db/compose")
                    .load().migrate();
            return;
        }
        SpringApplication.run(IncidentServiceApplication.class, args);
    }
}
