package io.sentinelops.incident.config;

import jakarta.servlet.DispatcherType;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.*;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.oauth2.core.*;
import org.springframework.security.oauth2.jwt.*;
import org.springframework.security.oauth2.server.resource.authentication.*;
import org.springframework.security.web.AuthenticationEntryPoint;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.access.AccessDeniedHandler;

@Configuration(proxyBeanMethods = false)
@EnableConfigurationProperties(SecurityConfiguration.Identity.class)
class SecurityConfiguration {
    @ConfigurationProperties("incident.jwt")
    record Identity(String audience, String client, List<Realm> realms) {}
    record Realm(String issuer, UUID tenant) {}

    private AuthenticationManager manager(Realm realm, Identity identity) {
        // Tokens carry the public issuer. Containers reach the same realm via Compose DNS.
        String internal = System.getenv("KEYCLOAK_INTERNAL_URL");
        String realmUrl = internal == null ? realm.issuer() : internal + java.net.URI.create(realm.issuer()).getPath();
        var decoder = NimbusJwtDecoder.withJwkSetUri(realmUrl + "/protocol/openid-connect/certs").build();
        decoder.setJwtValidator(validator(realm, identity));
        var converter = new JwtAuthenticationConverter();
        converter.setJwtGrantedAuthoritiesConverter(this::roles);
        var provider = new JwtAuthenticationProvider(decoder);
        provider.setJwtAuthenticationConverter(converter);
        return provider::authenticate;
    }

    OAuth2TokenValidator<Jwt> validator(Realm realm, Identity identity) {
        OAuth2TokenValidator<Jwt> claims = jwt -> {
            if (jwt.getAudience() != null && jwt.getAudience().contains(identity.audience())
                    && jwt.getExpiresAt() != null && jwt.getSubject() != null && !jwt.getSubject().isBlank()
                    && "Bearer".equals(jwt.getClaims().get("typ"))
                    && (identity.client().equals(jwt.getClaims().get("azp")) || "sentinelops-web".equals(jwt.getClaims().get("azp")))
                    && realm.tenant().toString().equals(jwt.getClaims().get("tenant_id"))) {
                return OAuth2TokenValidatorResult.success();
            }
            return OAuth2TokenValidatorResult.failure(new OAuth2Error("invalid_token"));
        };
        return new DelegatingOAuth2TokenValidator<>(JwtValidators.createDefaultWithIssuer(realm.issuer()), claims);
    }

    private Collection<GrantedAuthority> roles(Jwt jwt) {
        if (!(jwt.getClaims().get("realm_access") instanceof Map<?, ?> access)
                || !(access.get("roles") instanceof Collection<?> roles)) {
            return List.of();
        }
        List<GrantedAuthority> authorities = new ArrayList<>();
        for (String role : List.of("Admin", "Engineer", "Viewer")) {
            if (roles.contains(role)) authorities.add(new SimpleGrantedAuthority("ROLE_" + role));
        }
        return authorities;
    }

    @Bean
    SecurityFilterChain security(HttpSecurity http, Identity identity) throws Exception {
        // Only configured issuers can select a decoder. Never construct a URL from an incoming token.
        Map<String, AuthenticationManager> trusted = new HashMap<>();
        for (Realm realm : identity.realms()) {
            if (trusted.putIfAbsent(realm.issuer(), manager(realm, identity)) != null) {
                throw new IllegalArgumentException("Duplicate Keycloak issuer");
            }
        }
        var resolver = new JwtIssuerAuthenticationManagerResolver(trusted::get);
        AuthenticationEntryPoint unauthorized = (request, response, failure) -> {
            response.setHeader("WWW-Authenticate", "Bearer");
            error(response, 401, "UNAUTHORIZED", "A valid access token is required");
        };
        AccessDeniedHandler forbidden = (request, response, failure) ->
                error(response, 403, "FORBIDDEN", "Insufficient permissions");
        return http.csrf(csrf -> csrf.disable())
                .sessionManagement(s -> s.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
                .authorizeHttpRequests(auth -> auth
                        .dispatcherTypeMatchers(DispatcherType.ERROR).permitAll()
                        .requestMatchers(HttpMethod.GET, "/actuator/health").permitAll()
                        .requestMatchers(HttpMethod.GET, "/api/v1/sources", "/api/v1/monitors", "/api/v1/monitors/**").hasRole("Admin")
                        .requestMatchers(HttpMethod.POST, "/api/v1/sources", "/api/v1/monitors", "/api/v1/monitors/**").hasRole("Admin")
                        .requestMatchers(HttpMethod.GET, "/api/v1/incidents", "/api/v1/incidents/{id}",
                                "/api/v1/monitoring", "/api/v1/events", "/api/v1/dashboard").hasAnyRole("Engineer", "Viewer")
                        .requestMatchers(HttpMethod.POST, "/api/v1/incidents/{id}/ack",
                                "/api/v1/incidents/{id}/resolve", "/api/v1/incidents/{id}/feedback").hasRole("Engineer")
                        .anyRequest().denyAll())
                .exceptionHandling(errors -> errors.authenticationEntryPoint(unauthorized).accessDeniedHandler(forbidden))
                .oauth2ResourceServer(oauth -> oauth.authenticationManagerResolver(resolver)
                        .authenticationEntryPoint(unauthorized).accessDeniedHandler(forbidden))
                .build();
    }

    private void error(HttpServletResponse response, int status, String code, String message) throws IOException {
        response.setStatus(status);
        response.setContentType("application/json");
        response.getWriter().printf("""
                {"code":"%s","message":"%s","traceId":"%s"}
                """, code, message, UUID.randomUUID());
    }
}
