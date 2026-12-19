package io.sentinelops.incident.repository;

import io.sentinelops.incident.domain.*;
import java.util.List;
import java.util.UUID;

public interface SourceRepository {
    Source create(Actor actor, String name, String resourceId);
    List<Source> sources(UUID tenant, Cursor after, int limit);
}
