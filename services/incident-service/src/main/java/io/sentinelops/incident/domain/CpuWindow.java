package io.sentinelops.incident.domain;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.util.HashSet;
import java.util.List;
import java.util.UUID;

public record CpuWindow(List<Sample> samples) {
    public record Sample(UUID sampleId, String resourceId, Instant observedAt, String metric, BigDecimal value) {}

    public CpuWindow {
        if (samples == null || samples.size() != 3) throw new IllegalArgumentException("Expected three readings");
        var seen = new HashSet<UUID>();
        Sample previous = null;
        for (Sample sample : samples) {
            if (sample == null || sample.sampleId() == null || !seen.add(sample.sampleId())
                    || sample.resourceId() == null || !sample.resourceId().matches("[a-z0-9][a-z0-9._-]{0,127}")
                    || !"cpu_percent".equals(sample.metric()) || sample.observedAt() == null
                    || sample.value() == null || sample.value().signum() < 0
                    || sample.value().compareTo(BigDecimal.valueOf(100)) > 0) {
                throw new IllegalArgumentException("Invalid CPU reading");
            }
            if (previous != null) {
                Duration gap = Duration.between(previous.observedAt(), sample.observedAt());
                if (!previous.resourceId().equals(sample.resourceId())
                        || gap.compareTo(Duration.ofSeconds(45)) < 0 || gap.compareTo(Duration.ofSeconds(75)) > 0) {
                    throw new IllegalArgumentException("Inconsistent window");
                }
            }
            previous = sample;
        }
        samples = List.copyOf(samples);
    }

    public String resourceId() {
        return samples.getFirst().resourceId();
    }

    public int score() {
        return samples.stream().allMatch(s -> s.value().compareTo(BigDecimal.valueOf(90)) >= 0) ? 1 : 0;
    }
}
