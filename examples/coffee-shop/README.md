# Fieldwork Coffee

A small local shop for testing SentinelOps. Products, prices and checkout run in FastAPI. The cart stays in the browser. Demo orders return a confirmation number without saving customer information or charging money.

From the repository root, run the following once if your environment is missing dependencies.

```bash
.venv/bin/python -m pip install -r examples/coffee-shop/requirements.txt
```

Start the store with `./scripts/run-shop.sh`. Open [Fieldwork Coffee](http://127.0.0.1:3105/) and try adding a bag, changing the quantity and checking out. Keep the server running. A simulated shopper requests the catalog about once a second, even when the page is closed.

## Connect to SentinelOps

1. Start the [SentinelOps stack](../../frontend/README.md). Restart the incident service if it was running before the shop was added. The default launcher includes `http://127.0.0.1:3105`. If you use a custom MONITOR_ORIGINS list, append that origin to it.
2. Sign in as Admin. Under **Services → My projects → New project**, enter **Fieldwork Coffee**, choose **JSON metrics**, and paste `http://127.0.0.1:3105/metrics.json`. Click **Connect**.
3. Wait for three healthy readings, about 90 seconds. Sign in as Engineer to see charts and manage incidents.
4. In the shop, select **HTTP 503**. Catalog and checkout requests fail while the metrics endpoint stays available. Two anomalous windows among the last three valid readings can open an incident before model training finishes.
5. Select **Normal** or wait two minutes. Allow another 30 seconds for failed requests to leave the rolling window, plus one polling interval. Check the error rate, acknowledge the incident and resolve it with a recovery note.
6. Repeat with **Slow requests** for 1.4-second catalog and checkout delays. Leave the shop running normally for about 30 minutes to collect 60 eligible readings for the first model.

The metrics endpoint reports p95 response time, server error fraction and throughput for the last 30 seconds of catalog and checkout requests. CPU and memory measure the store process as fractions of host capacity. The health and metrics routes are excluded from traffic counts. For a separate availability-only test use HTTP health with `http://127.0.0.1:3105/health`. Pause monitors before stopping the shop to avoid a deliberate outage alert.

Run tests with `.venv/bin/python -m pytest -q examples/coffee-shop` using pytest and pytest-asyncio.

## Simulate shoppers

Keep the shop and SentinelOps running. In a new terminal at the repository root run one of these commands.

```bash
# 5,000 visitors with extra browsing, comparison and price checks
./scripts/simulate-shop.sh

# Original lighter workload
./scripts/simulate-shop.sh --users 1000

# A smaller sale with a recovery period
./scripts/simulate-shop.sh --mode rush

# 35 minutes of ordinary shopping for collecting a training baseline
./scripts/simulate-shop.sh --mode normal --seconds 2100

# 3 minutes including a temporary 1.4-second delay
./scripts/simulate-shop.sh --mode incident
```

The script only targets the local demo on port 3105. Use one run at a time. Each simulated shopper browses the catalog, sometimes revisits it, picks quantities in a local cart and either leaves or posts an order. In the default ramp, each new visitor gets a distinct ID and a private cart. Groups arrive every 18 seconds and arrivals within each group are staggered. Some visitors return to the catalog. Ten groups grow from 100 to 800 arrivals per group for a total of 5,000 visitors. Shoppers who stay after the first page request two to four additional catalog views and refresh prices before their checkout decision. Returning shoppers request the catalog again after 12–28 seconds. Each phase counts actions occurring during its time window. The cart runs on the client just like the demo website. Home, catalog and checkout requests use the local HTTP server. The store measures only catalog and checkout traffic. No money changes hands. The percentages and timing illustrate store behavior and are not fitted to real customers.

The default ramp lasts 180 seconds plus time for the last shoppers to finish. It limits shopper traffic to 240 request starts per second and 24 in flight. The lighter profile caps requests at 32 per second and 16 in flight. Three consecutive samples with CPU at least 85% or less than 2 GiB available memory pause requests. Thirty consecutive high-pressure samples stop the run. Change the duration with `--seconds` (30–3600, minimum 120 for ramp and 160 for incident mode) and the random sequence with `--seed`. Incident mode deliberately slows the whole local store, including manual checkouts. The script resets it in a cleanup step and the shop also expires the fault after two minutes. Recovery can take another 30 seconds to clear old samples. Incidents require manual resolution.

Open **Overview** or **Services → My projects → Fieldwork Coffee** as an Engineer or Viewer in the local development tenant. The live panel polls the shop's `/metrics.json` about every two seconds, after Spring checks access. The chart shows the last two minutes since opening the view. CPU is the shop process share of WSL CPU capacity. Memory is its resident memory in MiB and as a share of WSL RAM. The request rate, p95 latency and error rate describe catalog and checkout requests in the previous 30 seconds. The regular Kafka and model pipeline continues to sample every 30 seconds.

The default run uses HTTP requests only. No additional CPU or memory is reserved to hit a target. Memory can remain nearly flat when the shop reuses existing allocations. Each completed run saves its measurements and checkout totals under `reports/coffee-shop/`.
