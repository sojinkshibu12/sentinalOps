"""Sample a Prometheus job every 30 seconds and relay durable snapshots to Kafka."""

import asyncio
import json
import logging
import math
import os
import re
import signal
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
from aiokafka import AIOKafkaProducer  # type: ignore[import-untyped]
from aiokafka.errors import KafkaError  # type: ignore[import-untyped]

LOG = logging.getLogger("collector")
INTERVAL = 30
METRICS = "telemetry.metrics.v1"
WINDOW = "telemetry.window.v1"


@dataclass(frozen=True)
class Target:
    """One Prometheus job and its total provisioned resource budgets."""

    tenant: UUID
    resource: str
    source: UUID | None
    job: str
    cores: float
    memory: int
    histogram: str
    status_label: str

    @classmethod
    def load(cls) -> "Target":
        """Read deployment settings, rejecting unsafe selectors and zero limits."""
        source = os.getenv("SOURCE_UUID")
        target = cls(
            UUID(os.environ["TENANT_ID"]),
            os.environ["SOURCE_ID"],
            UUID(source) if source else None,
            os.environ["PROMETHEUS_JOB"],
            float(os.environ["CPU_CORES"]),
            int(os.environ["MEMORY_BYTES"]),
            os.environ["HTTP_DURATION_METRIC"],
            os.environ["HTTP_STATUS_LABEL"],
        )
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,127}", target.resource):
            raise ValueError("Invalid SOURCE_ID")
        if not target.job or not all(
            re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", name)
            for name in (target.histogram, target.status_label)
        ):
            raise ValueError("Invalid job, metric or label")
        if not math.isfinite(target.cores) or target.cores <= 0 or target.memory <= 0:
            raise ValueError("Resource budgets must be positive")
        return target

    def queries(self) -> dict[str, str]:
        """Compute service-wide ratios and request-weighted mean latency."""
        job = "job=" + json.dumps(self.job)

        def rate(metric: str, extra: str = "") -> str:
            return f"sum(rate({metric}{{{job}{extra}}}[2m]))"

        count = self.histogram + "_count"
        requests = rate(count)
        labelled = rate(count, f',{self.status_label}=~"[1-5].."')
        errors = rate(count, f',{self.status_label}=~"5.."')
        queries = {
            "cpu": f"clamp_max({rate('process_cpu_seconds_total')} / {self.cores}, 1)",
            "memory": f"clamp_max(sum(process_resident_memory_bytes{{{job}}}) / {self.memory}, 1)",
            "requests_per_second": requests,
            "error_rate": f"({errors} or 0 * {labelled}) / {labelled}",
            "latency_ms": f"1000 * {rate(self.histogram + '_sum')} / {requests}",
        }
        return {
            key: f"({query}) and on() (min(up{{{job}}}) == 1)"
            for key, query in queries.items()
        }


def utc(timestamp: int) -> str:
    """Format Kafka timestamps with a UTC suffix."""
    return datetime.fromtimestamp(timestamp, UTC).isoformat().replace("+00:00", "Z")


async def read_metric(
    client: httpx.AsyncClient, query: str, timestamp: int
) -> float | None:
    """Distinguish unavailable or undefined data from measured zero."""
    try:
        response = await client.get(
            "/api/v1/query", params={"query": query, "time": timestamp}
        )
        response.raise_for_status()
        body = response.json()
        if body["status"] != "success":
            return None
        results = body["data"]["result"]
        if len(results) != 1:
            return None
        value = float(results[0]["value"][1])
        return value if math.isfinite(value) and value >= 0 else None
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as error:
        LOG.warning("Prometheus query failed: %s", error)
        return None


async def snapshot(
    client: httpx.AsyncClient, target: Target, now: int
) -> dict[str, object]:
    """Evaluate all five signals concurrently at the same instant."""
    queries = target.queries()
    values = await asyncio.gather(
        *(read_metric(client, q, now) for q in queries.values())
    )
    return {
        "source_id": target.resource,
        "tenant_id": str(target.tenant),
        "event_id": str(uuid4()),
        "observed_at": utc(now),
        **dict(zip(queries, values, strict=True)),
        "missing_metric_percentage": 100 * values.count(None) / len(values),
    }


@dataclass
class Store:
    """Keep pending Kafka records and the last two minutes of CPU samples."""

    db: sqlite3.Connection

    def __post_init__(self) -> None:
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS pending (
                id INTEGER PRIMARY KEY, topic TEXT, partition_key TEXT, trace TEXT, body TEXT);
            CREATE TABLE IF NOT EXISTS readings (
                stream TEXT, observed INTEGER, sample_id TEXT, cpu REAL, PRIMARY KEY(stream, observed));
        """)

    def enqueue(
        self, topic: str, key: str, trace: str, body: dict[str, object]
    ) -> None:
        """Write an immutable event for retries with the original IDs."""
        self.db.execute(
            "INSERT INTO pending(topic, partition_key, trace, body) VALUES (?,?,?,?)",
            (topic, key, trace, json.dumps(body, allow_nan=False)),
        )

    def save(self, target: Target, now: int, data: dict[str, object]) -> None:
        """Commit a snapshot and any complete Day 7 window atomically."""
        key = f"{target.tenant}:{target.source or target.resource}"
        trace = str(uuid4())
        with self.db:
            self.enqueue(METRICS, key, trace, data)
            if target.source is None:
                return
            self.db.execute("DELETE FROM readings WHERE observed < ?", (now - 130,))
            self.db.execute(
                "INSERT OR REPLACE INTO readings VALUES (?,?,?,?)",
                (key, now, data["event_id"], data["cpu"]),
            )
            rows = self.db.execute(
                "SELECT observed,sample_id,cpu FROM readings WHERE stream=? ORDER BY observed DESC LIMIT 5",
                (key,),
            ).fetchall()
            if len(rows) != 5:
                return
            # The detector expects 60-second spacing. Never interpolate a missing CPU reading.
            points = rows[4::-2]
            if any(
                cpu is None or abs(ts - (now - offset)) > 5
                for (ts, _, cpu), offset in zip(points, (120, 60, 0), strict=True)
            ):
                return
            samples = [
                {
                    "sampleId": uid,
                    "observedAt": utc(ts),
                    "resourceId": target.resource,
                    "metric": "cpu_percent",
                    "value": round(cpu * 100, 6),
                }
                for ts, uid, cpu in points
            ]
            self.enqueue(
                WINDOW,
                key,
                trace,
                {
                    "eventId": str(uuid4()),
                    "type": WINDOW,
                    "occurredAt": utc(now),
                    "tenantId": str(target.tenant),
                    "aggregateId": str(target.source),
                    "payload": {"samples": samples},
                },
            )

    async def deliver(self, producer: AIOKafkaProducer) -> bool:
        """Delete only after a broker acknowledgement. A crash can redeliver the same ID."""
        row = self.db.execute("SELECT * FROM pending ORDER BY id LIMIT 1").fetchone()
        if row is None:
            return False
        sequence, topic, key, trace, body = row
        await producer.send_and_wait(
            topic,
            body.encode(),
            key=key.encode(),
            headers=[("traceId", trace.encode())],
        )
        with self.db:
            self.db.execute("DELETE FROM pending WHERE id=?", (sequence,))
        LOG.info("Delivered %s traceId=%s", topic, trace)
        return True


async def relay(store: Store) -> None:
    """Reconnect with bounded backoff independently from collection."""
    delay = 1
    while True:
        try:
            async with AIOKafkaProducer(
                bootstrap_servers=os.environ["KAFKA_BOOTSTRAP_SERVERS"],
                enable_idempotence=True,
                acks="all",
            ) as producer:
                while True:
                    if not await store.deliver(producer):
                        await asyncio.sleep(0.5)
                    delay = 1
        except (KafkaError, OSError) as error:
            LOG.warning("Kafka unavailable, retry in %ss: %s", delay, error)
            await asyncio.sleep(delay)
            delay = min(delay * 2, INTERVAL)


async def collect(client: httpx.AsyncClient, target: Target, store: Store) -> None:
    """Sample immediately and use monotonic deadlines to avoid interval drift."""
    deadline = time.monotonic()
    while True:
        now = int(time.time())
        data = await snapshot(client, target, now)
        store.save(target, now, data)
        LOG.info("Collected %s", json.dumps(data))
        deadline += INTERVAL
        while deadline <= time.monotonic():
            deadline += INTERVAL
        await asyncio.sleep(deadline - time.monotonic())


async def main() -> None:
    """Run both tasks until shutdown or an unexpected worker failure."""
    target = Target.load()
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    with closing(sqlite3.connect(os.environ["COLLECTOR_DB"])) as db:
        store = Store(db)
        async with httpx.AsyncClient(
            base_url=os.environ["PROMETHEUS_URL"], timeout=5
        ) as client, asyncio.TaskGroup() as tasks:
            reader = tasks.create_task(collect(client, target, store))
            sender = tasks.create_task(relay(store))
            await stop.wait()
            reader.cancel()
            sender.cancel()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
