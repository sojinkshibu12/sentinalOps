package io.sentinelops.incident.dto;

import jakarta.validation.constraints.*;

public record FeedbackRequest(@Positive int expectedVersion,
                              @NotNull @Pattern(regexp = "[a-z-]{1,64}") String problem,
                              @NotNull Boolean helpful, @Size(max = 2000) String note) {}
