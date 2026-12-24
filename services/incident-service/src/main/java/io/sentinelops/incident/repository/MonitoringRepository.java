package io.sentinelops.incident.repository;

import java.util.Map;
import java.util.UUID;

public interface MonitoringRepository {
    Map<String,Object> snapshot(UUID tenant, int hours, String resource, String scope);
    String revision(UUID tenant);
}
