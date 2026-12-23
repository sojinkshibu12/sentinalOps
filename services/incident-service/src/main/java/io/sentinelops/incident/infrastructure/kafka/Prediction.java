package io.sentinelops.incident.infrastructure.kafka;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

record Prediction(UUID event_id, UUID tenant_id, Instant observed_at, String source, Boolean anomaly,
                  Double score, Double threshold, String model_version, String mode, Integer history_size,
                  Boolean missing_data, List<String> problems, Double error_rate, Double latency_ms) {
    Prediction {
        if (event_id == null || tenant_id == null || observed_at == null || source == null
                || !source.matches("[a-z0-9][a-z0-9._-]{0,127}") || anomaly == null || missing_data == null
                || !ratio(score) || !ratio(threshold) || anomaly != (score >= threshold)
                || history_size == null || history_size < 1 || history_size > 5
                || !("v1".equals(model_version) || "rules-v1".equals(model_version))
                || !("active".equals(mode) || "shadow".equals(mode))
                || error_rate != null && !ratio(error_rate)
                || latency_ms != null && (!Double.isFinite(latency_ms) || latency_ms < 0)) {
            throw new IllegalArgumentException("Invalid prediction");
        }
        problems = problems == null ? List.of() : List.copyOf(problems);
    }

    private static boolean ratio(Double n) {
        return n != null && n >= 0 && n <= 1;
    }

    int impact() {
        if (error_rate != null && error_rate >= 0.5) return 3;
        if (error_rate != null && error_rate >= 0.05 || latency_ms != null && latency_ms >= 1000
                || problems.contains("pod-restarts")) return 2;
        return problems.isEmpty() ? 0 : 1;
    }
}
