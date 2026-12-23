import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import inference as api
import pytest
from fastapi.testclient import TestClient

SAMPLE = json.loads(
    (
        Path(__file__).resolve().parents[2] / "contracts/examples/metrics.json"
    ).read_text()
)


@pytest.fixture(scope="module")
def client():
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("KAFKA_BOOTSTRAP_SERVERS", raising=False)
        with TestClient(api.app) as session:
            yield session


def test_model_and_health(client):
    for path in ["/health/live", "/health/ready", "/docs", "/openapi.json"]:
        assert client.get(path).status_code == 200
    result = client.post("/predict", json=SAMPLE).json()
    assert result["source"] == SAMPLE["source_id"]
    assert result["model_version"] == "v1"
    assert result["mode"] == "shadow"
    assert 0 <= result["score"] <= 1
    assert result["threshold"] == api.app.state.detector.config["threshold"]
    assert result["anomaly"] == (result["score"] >= result["threshold"])


@pytest.mark.parametrize(
    "changes",
    [
        {"cpu": 1.1},
        {"memory": -1},
        {"latency_ms": "20"},
        {"requests_per_second": -1},
        {"error_rate": True},
        {"cpu": None},
        {"source_id": "bad name"},
        {"observed_at": "yesterday"},
        {"other": 42},
        {"tenant_id": "unknown"},
    ],
)
def test_invalid(client, changes):
    assert client.post("/predict", json=SAMPLE | changes).status_code == 422


def test_missing(client):
    payload = SAMPLE | dict.fromkeys(api.LOCAL) | {"missing_metric_percentage": 100}
    assert client.post("/predict", json=payload).json()["missing_data"]


def message(payload):
    return SimpleNamespace(
        topic=api.INPUT,
        partition=1,
        offset=7,
        key=b"key",
        headers=(("traceId", b"test"),),
        value=json.dumps(payload).encode(),
    )


def test_history_and_delivery(client):
    stream = api.Stream(api.app.state.detector)
    producer, consumer = AsyncMock(), AsyncMock()

    def send(payload):
        asyncio.run(stream.handle(message(payload), producer, consumer))
        call = producer.send_and_wait.await_args
        assert call.args[0] == api.OUTPUT
        assert call.kwargs["key"] == b"key"
        assert call.kwargs["headers"] == [("traceId", b"test")]
        consumer.commit.assert_awaited_with({api.TopicPartition(api.INPUT, 1): 8})
        return json.loads(call.args[1])

    assert send(SAMPLE)["history_size"] == 1
    send(SAMPLE)
    assert producer.send_and_wait.await_count == 1
    assert send(SAMPLE | {"tenant_id": str(uuid4())})["history_size"] == 1
    assert send(SAMPLE | {"source_id": "other"})["history_size"] == 1
    second = SAMPLE | {"event_id": str(uuid4()), "observed_at": "2026-12-21T16:38:40Z"}
    assert send(second)["history_size"] == 2
    assert (
        send(
            second | {"event_id": str(uuid4()), "observed_at": "2026-12-21T16:40:40Z"}
        )["history_size"]
        == 1
    )


def test_failure_no_commit(client):
    stream = api.Stream(api.app.state.detector)
    producer, consumer = AsyncMock(), AsyncMock()
    producer.send_and_wait.side_effect = TimeoutError()
    with pytest.raises(TimeoutError):
        asyncio.run(stream.handle(message(SAMPLE), producer, consumer))
    consumer.commit.assert_not_awaited()
    assert not stream.history


def test_invalid_to_dlq(client):
    stream = api.Stream(api.app.state.detector)
    producer, consumer = AsyncMock(), AsyncMock()
    asyncio.run(stream.handle(message({}), producer, consumer))
    assert producer.send_and_wait.await_args.args[0] == api.DLQ
    consumer.commit.assert_awaited_once()


def test_collector_float_percentage(client):
    stream = api.Stream(api.app.state.detector)
    producer = AsyncMock()
    sample = SAMPLE | {"missing_metric_percentage": 0.0}
    asyncio.run(stream.publish(message(sample), producer))
    assert producer.send_and_wait.await_args.args[0] == api.OUTPUT


def test_active_fallback_breaker(monkeypatch):
    monkeypatch.setenv("PREDICTION_MODE", "active")
    detector = SimpleNamespace(
        window=5, predict=Mock(side_effect=RuntimeError("offline"))
    )
    stream = api.Stream(detector)
    producer = AsyncMock()
    for i in range(4):
        record = message(
            SAMPLE
            | {"event_id": str(uuid4()), "observed_at": f"2026-12-21T16:38:1{i}Z"}
        )
        asyncio.run(stream.publish(record, producer))
    assert detector.predict.call_count == 3
    result = json.loads(producer.send_and_wait.await_args.args[1])
    assert result["mode"] == "active"
    assert result["model_version"] == "rules-v1"
    assert result["anomaly"]
    assert "high-error-rate" in result["problems"]


def test_static_checks():
    sample = api.Snapshot.model_validate(
        SAMPLE
        | {
            "memory": 0.98,
            "database_latency_ms": 900,
            "kafka_consumer_lag": 3000,
            "pod_restarts": 2,
        }
    )
    assert {
        "high-cpu",
        "high-memory",
        "database-latency",
        "kafka-consumer-lag",
        "pod-restarts",
        "high-error-rate",
    } <= set(api.problems(sample))
    healthy = api.Snapshot.model_validate(
        SAMPLE | {"memory": 0.2, "cpu": 0.1, "error_rate": 0, "latency_ms": 50}
    )
    assert not api.problems(healthy)
