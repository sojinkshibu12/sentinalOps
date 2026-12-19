package io.sentinelops.incident.domain;

import java.util.List;
import java.util.Map;

public record Report(Incident incident, String explanation, Map<String, Object> guidance,
                     List<Map<String, Object>> evidence, List<Map<String, Object>> history) {}
