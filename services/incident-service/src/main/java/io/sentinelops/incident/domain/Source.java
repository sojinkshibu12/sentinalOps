package io.sentinelops.incident.domain;

import java.time.Instant;
import java.util.UUID;

public record Source(UUID sourceId, String name, String resourceId, Instant createdAt) {}
