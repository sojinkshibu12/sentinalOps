"""Exercise sampling, missing-data policy, publication and scheduling without a broker."""

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest

import collector as c


@pytest.fixture
def target(monkeypatch: pytest.MonkeyPatch) -> c.Target:
    for name, value in {
        "TENANT_ID": str(uuid4()),
        "SOURCE_ID": "checkout-service",
        "SOURCE_UUID": str(uuid4()),
        "PROMETHEUS_JOB": "checkout",
        "CPU_CORES": "2",
        "MEMORY_BYTES": "1000000",
        "HTTP_DURATION_METRIC": "http_request_duration_seconds",
        "HTTP_STATUS_LABEL": "status",
        "KAFKA_BOOTSTRAP_SERVERS": "broker:9092",
    }.items():
        monkeypatch.setenv(name, value)
    return c.Target.load()


@pytest.fixture
def store() -> Iterator[c.Store]:
    db = sqlite3.connect(":memory:")
    yield c.Store(db)
    db.close()


@pytest.mark.parametrize(
    "name,value",
    [
        ("CPU_CORES", "0"),
        ("MEMORY_BYTES", "0"),
        ("HTTP_STATUS_LABEL", "a}"),
        ("SOURCE_ID", "invalid id"),
        ("HTTP_DURATION_METRIC", "rate(1)"),
    ],
)
def test_invalid_config(
    target: c.Target, monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        c.Target.load()


async def test_snapshot(target: c.Target) -> None:
    queries = target.queries()
    assert 'status=~"5.."' in queries["error_rate"]
    assert "1000 *" in queries["latency_ms"]
    assert " / 2.0" in queries["cpu"]
    assert " / 1000000" in queries["memory"]
    values = dict(
        zip(queries.values(), ["0.85", "0.76", "150", "0", "850"], strict=True)
    )

    def reply(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        assert params["time"] == "120"
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {"result": [{"value": [120, values[params["query"]]]}]},
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(reply), base_url="http://prom"
    ) as client:
        data = await c.snapshot(client, target, 120)
        assert [data[key] for key in queries] == [0.85, 0.76, 150, 0, 850]
        assert data["missing_metric_percentage"] == 0
        values[queries["latency_ms"]] = "NaN"
        values[queries["cpu"]] = "+Inf"
        data = await c.snapshot(client, target, 120)
        assert data["cpu"] is None and data["latency_ms"] is None
        assert data["missing_metric_percentage"] == 40


async def test_failures_are_missing(target: c.Target) -> None:
    client = AsyncMock()
    client.get.side_effect = [
        httpx.TimeoutException("timeout"),
        httpx.Response(
            200, json={"status": "error"}, request=httpx.Request("GET", "http://prom")
        ),
        httpx.Response(
            200,
            json={"status": "success", "data": {"result": []}},
            request=httpx.Request("GET", "http://prom"),
        ),
        httpx.Response(200, json={}, request=httpx.Request("GET", "http://prom")),
        httpx.ConnectError("offline"),
    ]
    data = await c.snapshot(client, target, 120)
    assert data["missing_metric_percentage"] == 100
    assert all(data[key] is None for key in target.queries())


@pytest.mark.parametrize("missing", [False, True])
def test_day7_windows(store: c.Store, target: c.Target, missing: bool) -> None:
    for i in range(5):
        store.save(
            target,
            i * 30,
            {"cpu": None if missing and i == 2 else 0.85, "event_id": str(uuid4())},
        )
    records = store.db.execute("SELECT topic,body FROM pending ORDER BY id").fetchall()
    assert len(records) == (5 if missing else 6)
    if not missing:
        assert records[-1][0] == c.WINDOW
        samples = json.loads(records[-1][1])["payload"]["samples"]
        assert [s["observedAt"] for s in samples] == [c.utc(t) for t in (0, 60, 120)]
        assert all(s["value"] == 85 for s in samples)


async def test_retry_survives_restart(target: c.Target, tmp_path: Path) -> None:
    path = tmp_path / "collector.db"
    store = c.Store(sqlite3.connect(path))
    store.save(replace(target, source=None), 120, {"cpu": 0})
    producer = AsyncMock()
    producer.send_and_wait.side_effect = [OSError(), None]
    with pytest.raises(OSError):
        await store.deliver(producer)
    store.db.close()
    store = c.Store(sqlite3.connect(path))
    assert await store.deliver(producer)
    assert not await store.deliver(producer)
    first, second = producer.send_and_wait.await_args_list
    assert first == second
    assert first.args[0] == c.METRICS
    assert first.kwargs["key"] == f"{target.tenant}:{target.resource}".encode()
    store.db.close()


async def test_no_drift(
    target: c.Target, store: c.Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = MagicMock()
    clock.monotonic.side_effect = [1, 3, 3, 33, 33]
    clock.time.side_effect = [1, 31]
    monkeypatch.setattr(c, "time", clock)
    monkeypatch.setattr(
        c, "snapshot", AsyncMock(return_value={"cpu": 0, "event_id": "x"})
    )
    sleep = AsyncMock(side_effect=[None, asyncio.CancelledError()])
    monkeypatch.setattr(asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await c.collect(AsyncMock(), target, store)
    assert [call.args[0] for call in sleep.await_args_list] == [28, 28]


async def test_reconnect(
    target: c.Target, store: c.Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    producer = MagicMock()
    producer.__aenter__.side_effect = [OSError("offline"), AsyncMock()]
    monkeypatch.setattr(c, "AIOKafkaProducer", MagicMock(return_value=producer))
    sleep = AsyncMock(side_effect=[None, asyncio.CancelledError()])
    monkeypatch.setattr(asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await c.relay(store)
    assert [call.args[0] for call in sleep.await_args_list] == [1, 0.5]


async def test_graceful_shutdown(
    target: c.Target, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Signal shutdown after workers start and verify both are cancelled."""
    monkeypatch.setenv("COLLECTOR_DB", ":memory:")
    monkeypatch.setenv("PROMETHEUS_URL", "http://prom")
    loop = asyncio.get_running_loop()
    hook = MagicMock()
    monkeypatch.setattr(loop, "add_signal_handler", hook)
    started = asyncio.Event()

    async def worker(*args: object) -> None:
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(c, "collect", worker)
    monkeypatch.setattr(c, "relay", worker)
    task = asyncio.create_task(c.main())
    await asyncio.wait_for(started.wait(), timeout=3)
    hook.call_args.args[1]()
    await asyncio.wait_for(task, timeout=3)
    assert hook.call_count == 2
