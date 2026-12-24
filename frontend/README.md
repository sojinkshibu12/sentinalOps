# SentinelOps console

From the repository root, start the backend in one terminal.

```bash
source scripts/activate.sh
python -m pip install -r services/metrics-collector/requirements-endpoints.txt
COMPOSE_PROFILES=ai ./scripts/infra-up.sh
./scripts/run-incidents.sh
```

In another terminal, run `./scripts/run-frontend.sh`. This checks the existing local Keycloak clients and adds missing browser clients without resetting the realms. If Vite is already running, just open [live sign-in](http://127.0.0.1:5173/#login).

Choose **SentinelOps** and **Continue with Keycloak**. Use the `engineer` account to investigate and respond or `viewer` for read-only access. The local Engineer password is available with `cat .secrets/sentinelops-engineer` at the repository root. Admin accounts manage registrations on Services. Keep credentials private.

The signed-out overview uses sample data. Live means the authenticated event stream is connected. Check **Services → Observed** for actual measurement freshness. A registered source needs a collector publishing active observations to populate charts. Older records can have gaps where measurements were unavailable. The AI model page distinguishes offline test statistics from live scores. The JWT stays in memory and refreshes on demand. The dev server proxies /api to Spring. Keycloak accepts the exact loopback origins on port 5173.

Select an incident to inspect predictions, RCA and recommendations. Engineers can give feedback, acknowledge and resolve. Verify recovery before entering a resolution note. If the incident version changes, reload the report before retrying.

## Verification

From the project root run `./scripts/check-pipeline.sh` to check live measurements and `./scripts/test-incidents.sh` to check the isolated backend including Kafka, PostgreSQL, SSE, role checks and status transitions. In frontend run `npm run build` and, with the console running and Chrome installed, `npm test`. Set `LIVE_CONSOLE=1` for an additional read-only local sign-in check. Browser write tests use demo state.
