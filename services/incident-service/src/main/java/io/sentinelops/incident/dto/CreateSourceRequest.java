package io.sentinelops.incident.dto;

import jakarta.validation.constraints.*;

public record CreateSourceRequest(
        @NotBlank @Size(max = 120) String name,
        @NotNull @Pattern(regexp = "[a-z0-9][a-z0-9._-]{0,127}") String resourceId) {}
