package io.sentinelops.incident.domain;

import java.time.Instant;
import java.util.UUID;

public record Cursor(Instant time, UUID id) {}
