package io.sentinelops.incident.dto;

import com.fasterxml.jackson.annotation.JsonUnwrapped;
import io.sentinelops.incident.domain.Incident;
import io.sentinelops.incident.domain.Report;
import java.util.List;
import java.util.Map;

public record IncidentReport(@JsonUnwrapped Incident incident, String explanation, Map<String, Object> guidance,
                             List<Map<String, Object>> evidence, List<Map<String, Object>> history) {
    public IncidentReport(Report report) {
        this(report.incident(), report.explanation(), report.guidance(), report.evidence(), report.history());
    }
}
