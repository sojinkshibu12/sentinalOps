package io.sentinelops.incident.domain;

import java.util.UUID;

public record Actor(UUID tenantId, String subject) {}
