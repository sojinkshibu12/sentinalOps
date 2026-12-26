# Run SentinelOps in Docker

Use Docker Engine with BuildKit, Compose v2, Bash and OpenSSL. Run commands from the repository root. Python 3 is needed for the smoke test.

The `stack` profile runs the React console behind Nginx, Spring Boot, the Prometheus collector, the endpoint worker, anomaly detection and RCA alongside the existing infrastructure. Stop any host copies of the API, endpoint worker and Vite first to avoid competing for ports or polling the same sources. The default development setup and the `ai` profile remain available.

## Start locally

The inference container mounts a trusted model read-only. Check for `anomaly_model.pkl` and `preprocessing.json` in `ml/models/isolation/local`, or set `MODEL_DIR` in `.env` to a compatible directory. If missing, follow the [ML setup](../ml/README.md) and run these commands in the ML virtual environment.

```bash
python ml/datasets/fetch_rca.py
python -m ml.training.prepare
python -m ml.training.train
```

Build and start the local stack. The launcher creates missing local secrets and copies `.env.example` only if `.env` is absent.

```bash
COMPOSE_PROFILES=stack ./scripts/infra-up.sh --build
./scripts/check-images.sh
python3 scripts/check-stack.py
```

With the images already cached, use `COMPOSE_PROFILES=stack ./scripts/infra-up.sh --no-build --pull never`. Keep the same secrets when reusing volumes. The database initializer verifies the application login and leaves existing passwords unchanged.

Open [the console](http://127.0.0.1:5173/#login), select **SentinelOps** and continue with Keycloak. Sign in as `engineer` using the password in `.secrets/sentinelops-engineer`. Use `admin` to add endpoints. The smoke test uses the local viewer account and checks health, anonymous rejection, dashboard access and server-sent events through Nginx.

```bash
docker compose --profile stack ps
docker compose --profile stack logs --tail 50 incident-service endpoint-worker
# Stop and retain named volumes
docker compose --profile stack down
```

## Networking and monitoring

- Keep the default browser ports 5173 and 8180 for the shipped Keycloak client. Changing `FRONTEND_PORT` requires matching redirects and origins in Keycloak. Rebuild the frontend after changing `KEYCLOAK_PORT` because Vite embeds the browser URL. Spring validates the public issuer and fetches signing keys over the internal network.
- For an HTTP monitor, try `http://rca-service:8001/health`. Add other trusted origins to `MONITOR_ORIGINS` for both the API and worker. Public HTTPS monitoring defaults to off. Loopback in a container points to that container. Host projects need an address reachable from the worker. Review existing loopback monitors when switching from host mode.
- The worker has no Docker socket or host process access. Use project metrics endpoints for CPU and memory. The Vite-only coffee shop process panel is omitted from the packaged console.
- Grafana is registered on startup. The collector sends AI telemetry by default. For additional `telemetry.window.v1` events, set `COLLECTOR_SOURCE_UUID` to the registered Grafana ID for this database and restart the collector. Avoid reusing an ID from another database.

## Image builds and releases

Run `docker compose --profile stack build` to build only. The six images default to `ghcr.io/sojinkshibu12/sentinalops/<service>:0.1.0`. Override `IMAGE_PREFIX` and `IMAGE_VERSION` as needed. A registry name on a local image does not upload it.

The [release workflow](../.github/workflows/images.yml) runs on pushed version tags such as `v0.1.0`. It validates the version, builds and checks all six images, then uses the workflow token with package write access to publish under the lowercase repository path. It strips the leading v and skips the latest tag. Branch pushes do not publish. The model and runtime secrets stay outside the images.

The application containers use numeric non-root users, read-only root filesystems, temporary writable storage, dropped capabilities, resource limits and health checks. This Compose deployment targets local use. Before public deployment, replace development Keycloak settings and file secrets, configure TLS and authenticated broker traffic, and plan backups and failover for the single-node services.
