package io.sentinelops.incident.dto;

import jakarta.validation.constraints.Positive;

public record TransitionRequest(@Positive int expectedVersion, String note) {}
