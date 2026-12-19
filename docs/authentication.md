# Day 6 · Keycloak and API access

## Sign in locally

Run these commands from the repository root. The API listens on 127.0.0.1:8080 and Keycloak on 127.0.0.1:8180 by default.

```bash
scripts/infra-up.sh
scripts/run-incidents.sh
```

In a second terminal, get the generated Viewer password, then start a browser login.

```bash
cat .secrets/sentinelops-viewer
TOKEN=$(scripts/incident-token.py)
```

Open the printed URL in a browser on the same machine. Sign in as `viewer` with the password from the file. The CLI listens on 127.0.0.1:8765 for up to three minutes. After the browser confirms sign-in, use the token in that same terminal.

```bash
api=http://127.0.0.1:8080/api/v1
curl -i -H "Authorization: Bearer $TOKEN" "$api/dashboard"
curl -i -H "Authorization: Bearer $TOKEN" "$api/incidents"
curl -i -H "Authorization: Bearer $TOKEN" "$api/sources"
```

Expect 200, 200 and 403, respectively. An empty tenant returns zero counts. Tokens expire after five minutes. Sign in again for a fresh token. Use a new private browser session when switching identities to avoid reusing an existing SSO session.

## Permissions

| Role | Demo username | Allowed operations |
|---|---|---|
| Admin | admin | Manage users in this realm's Keycloak console and register or list sources through the API |
| Engineer | engineer | Read the incident dashboard, list and inspect incidents, acknowledge and resolve |
| Viewer | viewer | Read the incident dashboard, list and inspect incidents |

Passwords are in `.secrets/<realm>-<username>`. Access is additive for users assigned multiple roles. Admin alone grants no incident permissions. The shared Grafana infrastructure dashboard is separate from the tenant-specific `GET /api/v1/dashboard` endpoint. Grafana still uses its own login.

- [Primary realm user administration](http://127.0.0.1:8180/admin/sentinelops/console/) uses the `admin` user with `.secrets/sentinelops-admin`. Open **Users** to add or disable accounts. Assign the appropriate realm roles under **Role mapping**.
- [Lab realm administration](http://127.0.0.1:8180/admin/sentinelops-lab/console/) uses `.secrets/sentinelops-lab-admin`. Run `TOKEN=$(scripts/incident-token.py --realm sentinelops-lab)` for lab API access.
- The master realm `bootstrap` account uses `.secrets/keycloak-root`. Reserve it for local Keycloak configuration. Its tokens cannot access the incident API.

## Trust and storage

The [realm template](../infrastructure/docker/keycloak/realm.json) provisions two separate issuers. Each has a browser-based public client named `sentinelops-cli` using authorization code with PKCE S256 and a bearer-only audience named `incident-service`. The client attaches a fixed tenant UUID. The API maps each trusted issuer to exactly one tenant, checks its signing key, issuer, audience, authorized client, token type, subject, expiry and tenant claim, then reads only the three known realm roles. The old shared-key token helper is retired.

Database queries use the verified tenant ID. A missing or invalid token returns 401. A role mismatch returns 403. Authorized requests for incidents outside the caller's tenant return 404. The public health route remains available at `/actuator/health`. Existing access tokens may remain valid until expiry after user or role changes.

This Compose deployment is for local use. It uses HTTP on loopback, Keycloak development mode and a persistent `keycloak-data` volume. Initial import skips existing realms. Apply later realm changes through the console or a migration. Keep generated credentials private. Use TLS, managed secrets, a production database and separate runtime privileges before deploying outside development.

## Verify

```bash
python3 scripts/check-infra.py
scripts/test-incidents.sh
```

The integration script uses the six original generated accounts and their passwords. It checks user directory access, uses real authorization codes and signed tokens, and starts disposable PostgreSQL for API tests. Changes to those demo accounts or passwords affect these tests. Create separate accounts for manual experiments.
