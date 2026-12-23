# Local anomaly inference

The FastAPI service loads the trained local Isolation Forest and its preprocessing configuration once at startup. It reads [telemetry.metrics.v1](../../contracts/metrics.json) and writes [ai.prediction.v1](../../contracts/prediction.json). The existing Java CPU rule and its `ai.score.v1` events run independently.

The AI Compose profile defaults to **active** Kafka predictions. See [incident intelligence](../../docs/intelligence.md) for the persistence rule. Set `PREDICTION_MODE=shadow` to publish inspection-only predictions. The collector samples every 30 seconds using two-minute rates. Training used half-second lab windows. The resulting scores are experimental. Retrain and evaluate on representative collector data before relying on production alerts. Check missing data independently of model scores.

## Start with Docker Compose

Run from the repository root. On a fresh checkout first [train the model](../../ml/README.md#chronological-isolation-forest). The model directory is mounted read-only and must contain a trusted `anomaly_model.pkl` and `preprocessing.json`. Restart the container after replacing them.

```bash
./scripts/infra-up.sh
docker compose up -d --build --wait anomaly-detection
curl -fsS http://127.0.0.1:8000/health/ready
curl -fsS -H 'Content-Type: application/json' \
  -d @contracts/examples/metrics.json http://127.0.0.1:8000/predict
```

The optional Compose profile is `ai`. Explicitly naming the service activates it. To start everything together after training, use `COMPOSE_PROFILES=ai ./scripts/infra-up.sh`. The API binds to loopback on the host. Override `INFERENCE_PORT` in .env if necessary. This development endpoint has no authentication. Keep it local.

- [Swagger UI](http://127.0.0.1:8000/docs) provides the request schema.
- `POST /predict` accepts a single snapshot and never changes Kafka state. Use fractions for CPU, memory and errors. Use null for unavailable measurements. Missing percentage must match the five signals. Invalid input returns HTTP 422.
- `GET /health/live` checks the API process. `GET /health/ready` waits for model startup and Kafka partition assignment when Kafka is enabled.

## Inspect the stream

```bash
docker compose logs -f anomaly-detection
docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server kafka:29092 --topic ai.prediction.v1 --max-messages 2
```

Allow about a minute for two new snapshots. The consumer group `sentinelops-local-isolation-v1` starts at the latest offset on first use. Each result carries the input event ID, tenant, time, partition key and headers. Deduplicate downstream by tenant and input event ID. Offsets commit after broker acknowledgement. Delivery can repeat after a crash. Invalid records produce a diagnostic with the original topic, partition and offset on `ai.prediction.dlq`.

The consumer keeps up to five observations per tenant and source for up to 4,096 streams in memory. It ignores recent duplicates and stale timestamps. A gap over 45 seconds, eviction or restart resets history. The HTTP endpoint always starts with one observation, so its results may differ from the stream. Missing feature values use saved training medians. The `missing_data` flag is independent of `anomaly`.

## Development and shutdown

```bash
source .venv/bin/activate
python -m pip install -r services/anomaly-detection/requirements-dev.txt
python -m pytest -q services/anomaly-detection
docker compose stop anomaly-detection
```

Use `docker compose --profile ai down` to shut down the entire stack including inference. For an HTTP-only process after stopping the container, leave `KAFKA_BOOTSTRAP_SERVERS` unset and run `python -m uvicorn inference:app --app-dir services/anomaly-detection`.
