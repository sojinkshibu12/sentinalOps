# Incident management API

Java 21, Spring Boot, Spring JDBC and PostgreSQL. The [OpenAPI contract](../../contracts/openapi.yaml) describes the routes below. The separately planned metrics collector owns `/v1/samples`.

## Run locally

From the repository root, start the [Compose stack](../../docs/infrastructure.md) and launch the service in the foreground.

```bash
scripts/infra-up.sh
scripts/run-incidents.sh
```

The launcher provisions the local database login and runs Flyway migrations. The local callback creates tenants for two Keycloak realms. See the [login guide](../../docs/authentication.md) for accounts, browser sign-in and the security model.

In another terminal, use the Admin login to register a source.

```bash
api=http://127.0.0.1:8080/api/v1
token=$(scripts/incident-token.py)
auth="Authorization: Bearer $token"
curl -i -H "$auth" -H 'Content-Type: application/json' \
  -d '{"name":"Checkout","resourceId":"checkout-01"}' "$api/sources"
curl -sS -H "$auth" "$api/sources?limit=10"
```

## Routes

| Method and path under /api/v1 | Required role | Result |
|---|---|---|
| POST /sources | Admin | 201 with source ID, name, resource ID and creation time |
| GET /sources | Admin | Sources ordered by creation time and UUID descending |
| GET /dashboard | Engineer or Viewer | Counts by incident state for this tenant |
| GET /incidents | Engineer or Viewer | Incidents ordered by opening time and UUID descending |
| GET /incidents/{id} | Engineer or Viewer | Incident, explanation, evidence, guidance and audit history |
| POST /incidents/{id}/ack | Engineer | OPEN becomes ACKNOWLEDGED |
| POST /incidents/{id}/resolve | Engineer | ACKNOWLEDGED becomes RESOLVED with a required note |
| POST /incidents/{id}/feedback | Engineer | Record feedback on an attached recommendation without changing status |

Lists return `items` and an optional `nextCursor`. Pass it as `cursor` with the same filters. The default limit is 25 and the maximum is 100. Incident filters are `status` and `resourceId`.

New sources have no incidents. [Send a CPU window](../../docs/events.md) to open one. Run the integration tests below to exercise populated incidents without adding records to your local stack. When an incident exists, use the ID and current version from its response. This example assumes an open incident at version 1 with no intervening updates.

```bash
# Open the login link in a separate private browser session as engineer.
token=$(scripts/incident-token.py)
auth="Authorization: Bearer $token"
id='<incidentId>'
curl -sS -H "$auth" "$api/incidents/$id"
curl -i -H "$auth" -H 'Content-Type: application/json' \
  -d '{"expectedVersion":1}' "$api/incidents/$id/ack"
curl -i -H "$auth" -H 'Content-Type: application/json' \
  -d '{"expectedVersion":2,"note":"CPU and latency recovered"}' "$api/incidents/$id/resolve"
```

An invalid request returns 400. Missing or invalid authentication returns 401 and insufficient permissions returns 403. Missing and cross-tenant incidents both return 404. Duplicate source resource IDs, invalid transitions and stale writes return 409. Reload after a version conflict and review the latest evidence before retrying.

## Database guarantees

- A tenant can register a resource ID once. Composite foreign keys prevent cross-tenant references. Only one unresolved incident per tenant, source and rule is allowed.
- Indexed keyset pagination uses the timestamp and UUID pair. Incident detail reads use a repeatable-read transaction so state, evidence and audit history share one snapshot.
- The domain validates transitions. The SQL update matches tenant, ID and expected version, incrementing the version once. The transaction also appends an audit record and queues an outbox event. Source creation follows the same transaction pattern.
- The outbox stores source and incident snapshots pending publication. The processed-event key is tenant, consumer and event ID. Four Kafka groups record this key in the same transaction as their writes. A scheduled relay publishes committed events.

## Tests

Start Keycloak first with `scripts/infra-up.sh keycloak`. Run `scripts/test-incidents.sh` from the repository root using the original generated demo accounts. It starts disposable Kafka and PostgreSQL containers on random loopback ports and runs Maven verification with a real HTTP server. The rollback test intentionally forces an outbox constraint violation. Both containers stop on script exit. Running `mvn verify` alone in this module runs the domain and architecture checks and skips the live database suite.
