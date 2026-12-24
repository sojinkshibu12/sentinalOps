package io.sentinelops.incident.repository;

import io.sentinelops.incident.domain.Actor;
import java.util.*;

public interface EndpointRepository {
    List<Map<String,Object>> monitors(UUID tenant);
    void configure(Actor actor, UUID source, String kind, String url);
    UUID connect(Actor actor, String name, String resource, String kind, String url);
    void command(Actor actor, UUID source, String action);
}
