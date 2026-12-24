# Monitor a live storefront, API or application

One registered source represents one monitored endpoint. Give each project or deployment a distinct resource ID, such as `checkout-staging`. Models and readings are scoped to the tenant and source. Use a new source for a different application so its baseline starts clean.

## Start locally

For an existing checkout, install the host collector dependencies once. The default launcher accepts public HTTPS domains on port 443. Only connect projects you have permission to monitor.

```bash
source scripts/activate.sh
python -m pip install -r services/metrics-collector/requirements-endpoints.txt
COMPOSE_PROFILES=ai ./scripts/infra-up.sh
./scripts/run-incidents.sh
```

Use a second terminal for `./scripts/run-frontend.sh`. The incident launcher skips an already-running instance. To change origins, stop the old incident launcher with Ctrl+C before restarting it. The local defaults allow HTTP on 127.0.0.1 ports 8080, 8000, 8001 and 3105. Set an empty value to disable HTTP probing.

1. Open [live sign-in](http://127.0.0.1:5173/#login), select SentinelOps and use the Admin account. Read its password locally with `cat .secrets/sentinelops-admin`.
2. Open **Services → My projects**. Choose **New project**, enter a unique name such as `Acme Storefront`, choose **HTTP health**, paste the final HTTPS URL of your site, and press **Connect**. You can also choose an existing unconnected service. Registration and monitor setup commit together.
3. Wait about 30 seconds for the first check. A successful check means an HTTP 2xx response. Use a dedicated health path for dependencies such as database connectivity. To track checkout separately, add a second project named `Acme Checkout` with a safe GET health endpoint. Never submit real orders or payments as a health check.
4. Sign in as Engineer or Viewer. **My projects** limits the dashboard, incidents and AI statistics to connected HTTP and JSON projects. Select a project in **Services** to inspect its history. **All services including SentinelOps** restores the combined view. The local collectors keep running. Admins can pause individual resource monitors.
5. Engineers can acknowledge and resolve incidents. Two anomalies among the last three valid windows open an incident once three windows exist. **Pause** stops polling and cancels queued training. **Resume** retains history.

### Private networks and origin restrictions

Public HTTPS monitoring requires a DNS name with a public IPv4 address. The collector checks the resolved addresses on every request, connects to one checked IP, and verifies the certificate against the original domain. Redirects count as failures. Use a final destination URL without redirects. For a trusted private project, list the exact origins, separated by commas without spaces or trailing slashes.

```bash
MONITOR_ORIGINS=http://127.0.0.1:3105,https://staging.example.org ./scripts/run-incidents.sh
```

An explicit list disables other public origins by default. Set `MONITOR_PUBLIC_HTTPS=true` alongside the list to allow both. Set `MONITOR_PUBLIC_HTTPS=false` to disable public discovery. All Admins on this local installation share this network policy.

## Choose the measurement type

**HTTP health** accepts a read-only URL such as `http://127.0.0.1:3105/health`. It measures time to response headers and records success for 2xx responses. A failed request, timeout, redirect or non-2xx response counts as an error. The model learns latency. CPU, memory and traffic stay empty.

**JSON metrics** accepts an endpoint such as `http://127.0.0.1:3105/metrics.json`. Return a JSON object with these five numeric fields for the most recent interval.

```json
{"cpu":0.32,"memory":0.48,"latency_ms":103,"error_rate":0.01,"requests_per_second":52}
```

CPU, memory and error rate are fractions from 0 to 1. Latency and throughput must be nonnegative. Invalid or incomplete payloads appear as missing data and cannot train the model. The response must fit in 64 KiB uncompressed. Prometheus text and authenticated URLs require an adapter. The worker runs on the WSL host, so the URL must be reachable from WSL.

Only allow trusted origins with safe GET routes. Every tenant admin on this local installation can choose paths on those origins. The worker rejects URL credentials, queries and fragments, sends no account tokens, ignores proxy environment variables and follows no redirects. URLs are stored in PostgreSQL. Keep secrets out of paths.

## How learning works

- Rules flag CPU or memory at 90%, latency at 1,000 ms or error rate at 5%. They remain active after training. Missing samples and detected anomalies are excluded from training.
- After 60 eligible readings (about 30 minutes at 30-second intervals), the next cycle trains a 100-tree Isolation Forest. Each source uses up to its latest 1,000 eligible readings. The oldest 80% fit an initial forest. The newest 20% calibrate a provisional cutoff using the 98th percentile with a 0.55 floor. The final forest fits the whole eligible set. This heuristic needs validation with labeled incidents for your application.
- After 10 more eligible readings, choose **Retrain** to create the next version. The first fit is automatic. Later changes require an Admin. PostgreSQL saves the feature order, baseline, threshold and version so the worker can rebuild the forest after restart. Model scores indicate unusual behavior. The original lab model's evaluation numbers do not measure custom endpoint accuracy.
- The local worker samples Compose CPU relative to configured quotas and memory relative to container limits. Host process CPU and memory are shares of the WSL host. Grafana retains the original Prometheus pipeline. Resource monitors learn CPU and memory only.
- The worker persists each prediction before publishing to Kafka on `ai.prediction.v1`. Failed sends retry on the next cycle. Spring handles deduplication, charts and incident creation. The worker exits when its incident launcher exits. Database history is persistent and currently has no automatic expiry.

## Local practice project

Use the [Fieldwork Coffee store](../examples/coffee-shop/README.md) for a complete example with a cart, demo checkout and temporary fault controls.
