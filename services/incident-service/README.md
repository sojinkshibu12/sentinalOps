# Incident service

Java 21 and Spring Boot scaffold for the [incident lifecycle](../../docs/architecture.md#processing-rules). The example supports acknowledgement and resolution in process. It exposes only the Actuator health endpoint. The [operator API](../../contracts/openapi.yaml), JWT authorization, PostgreSQL persistence and Kafka consumption are future work.

## Run from the repository root

```bash
source scripts/activate.sh
cd services/incident-service
mvn verify
java -jar target/incident-service-0.0.1-SNAPSHOT.jar
```

Check `curl http://127.0.0.1:8080/actuator/health` from another terminal. No Compose services are required.

## Package responsibilities

Packages live under `src/main/java/io/sentinelops/incident`.

| Package | Responsibility |
|---|---|
| domain | Immutable incident history and legal state transitions |
| application | Coordinate a version-checked transition using an injected repository and clock |
| repository | Define the storage interface used by the application |
| infrastructure | Implement atomic saves in memory for local development |
| controller | Adapt a request and a trusted principal to the use case |
| dto | Define input fields separately from the domain |
| exception | Represent state and version conflicts |
| config | Construct and connect dependencies using Spring beans |

Follow `IncidentLifecycleTest` for a complete example without Spring. Each history entry advances the version. The current model covers opening and status changes only. A future evidence consumer must also record evidence additions as versioned events.

The in-memory repository starts empty and loses data on restart. A PostgreSQL adapter must preserve the atomic version check and save audit history in the same transaction. Register the adapter in `IncidentConfiguration`. The use case depends only on the repository interface. `ArchitectureTest` checks the dependency boundaries during the build.
