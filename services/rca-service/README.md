# Dependency analysis

Run `docker compose up -d --build --wait rca-service` from the repository root. The [local API](http://127.0.0.1:8001/docs) exposes `GET /health` and `POST /analyze`. It is stateless and unauthenticated on loopback. Spring supplies only the incident tenant's observations. Set `RCA_URL` for Spring if changing the default address.

```text
frontend → api-gateway → order-service
                            ├── payment-service
                            ├── inventory-service
                            └── postgresql
```

```bash
curl -fsS -H 'Content-Type: application/json' http://127.0.0.1:8001/analyze -d '{
  "source":"frontend",
  "anomalies":[
    {"source":"frontend","observed_at":"2026-12-23T10:01:00Z","score":0.72},
    {"source":"postgresql","observed_at":"2026-12-23T10:00:00Z","score":0.81}
  ]
}'
```

Only observed components reachable from the affected source, including itself, are eligible. The earliest observation ranks first. Ties favor the deeper dependency and then alphabetical order. Each result includes the graph path, timestamp, score and seconds before the affected source. In the example, PostgreSQL leads by 60 seconds. Verify the hypothesis with logs or traces before acting. Edit `GRAPH` in [analysis_api.py](analysis_api.py) for another topology.

See the [pipeline guide](../../docs/intelligence.md) for integration, fallback and operator feedback.
