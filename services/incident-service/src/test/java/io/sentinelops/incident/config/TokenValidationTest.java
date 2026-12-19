package io.sentinelops.incident.config;

import io.sentinelops.incident.config.SecurityConfiguration.Identity;
import io.sentinelops.incident.config.SecurityConfiguration.Realm;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.security.oauth2.core.OAuth2TokenValidator;
import org.springframework.security.oauth2.jwt.Jwt;

import static org.junit.jupiter.api.Assertions.*;

class TokenValidationTest {
    private final Realm realm = new Realm("https://identity.example/realms/test", UUID.randomUUID());
    private final Identity settings = new Identity("incident-service", "sentinelops-cli", List.of(realm));
    private final OAuth2TokenValidator<Jwt> validator = new SecurityConfiguration().validator(realm, settings);

    private Jwt.Builder claims() {
        return Jwt.withTokenValue("fixture").header("alg", "RS256").issuer(realm.issuer())
                .subject("operator").audience(List.of(settings.audience())).expiresAt(Instant.now().plusSeconds(300))
                .claim("tenant_id", realm.tenant().toString()).claim("azp", settings.client()).claim("typ", "Bearer");
    }

    @Test
    void requiresTheExpectedIssuerTenantAndSubject() {
        assertFalse(validator.validate(claims().build()).hasErrors());
        assertTrue(validator.validate(claims().issuer("https://other.example").build()).hasErrors());
        assertTrue(validator.validate(claims().subject(" ").build()).hasErrors());
        assertTrue(validator.validate(claims().claim("tenant_id", UUID.randomUUID().toString()).build()).hasErrors());
        assertTrue(validator.validate(claims().claims(c -> c.remove("tenant_id")).build()).hasErrors());
    }

    @Test
    void requiresAnUnexpiredAccessTokenForThisApiAndClient() {
        assertTrue(validator.validate(claims().claims(c -> c.remove("exp")).build()).hasErrors());
        assertTrue(validator.validate(claims().expiresAt(Instant.now().minusSeconds(120)).build()).hasErrors());
        assertTrue(validator.validate(claims().audience(List.of("other")).build()).hasErrors());
        assertTrue(validator.validate(claims().claim("azp", "other").build()).hasErrors());
        assertTrue(validator.validate(claims().claim("typ", "ID").build()).hasErrors());
    }
}
