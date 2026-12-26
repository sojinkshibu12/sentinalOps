"""Local endpoint probes, per-source baselines and reliable prediction delivery."""

import asyncio
import json
import logging
import math
import os
import re
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from ipaddress import IPv4Address
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import numpy as np
import psutil
import psycopg
from aiokafka import AIOKafkaProducer
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from sklearn.ensemble import IsolationForest

BLOCKED = {IPv4Address("168.63.129.16")}  # Azure virtual infrastructure address
logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
FEATURES = {
    "http": ["latency_ms"],
    "resources": ["cpu", "memory"],
    "json": ["latency_ms", "cpu", "memory", "error_rate", "requests_per_second"],
}
LIMITS = {
    "cpu": (0.9, "high-cpu"),
    "memory": (0.9, "high-memory"),
    "latency_ms": (1000, "latency"),
    "error_rate": (0.05, "high-error-rate"),
}


def parse_metrics(body):
    data = json.loads(body)
    metrics = {}
    for field in FEATURES["json"]:
        value = data[field]
        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or value < 0
            or value > 1e15
            or (field in ("cpu", "memory", "error_rate") and value > 1)
        ):
            raise ValueError(field)
        metrics[field] = float(value)
    return metrics


async def destination(url):
    """Resolve unlisted sites once per probe and connect to the approved IP."""
    parts = urlsplit(url)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username is not None
        or any(c in url for c in ("?", "#", chr(92)))
    ):
        return None
    headers = {"Accept-Encoding": "identity"}
    if f"{parts.scheme}://{parts.netloc}" in os.getenv("MONITOR_ORIGINS", "").split(
        ","
    ):
        return url, headers, {}
    host = parts.hostname
    if (
        os.getenv("MONITOR_PUBLIC_HTTPS", "").lower() != "true"
        or parts.scheme != "https"
        or parts.port not in (None, 443)
        or not re.fullmatch(r"[a-z0-9.-]+[.][a-z]{2,63}", host)
    ):
        return None
    records = await asyncio.get_running_loop().getaddrinfo(
        host, 443, family=socket.AF_INET, type=socket.SOCK_STREAM
    )
    addresses = [IPv4Address(r[4][0]) for r in records]
    if not addresses or any(
        not ip.is_global or ip.is_multicast or ip.is_reserved or ip in BLOCKED
        for ip in addresses
    ):
        return None
    headers["Host"] = host
    pinned = httpx.URL(url).copy_with(host=str(addresses[0]))
    return pinned, headers, {"sni_hostname": host}


async def probe(row):
    try:
        async with (
            asyncio.timeout(6),
            httpx.AsyncClient(
                timeout=5, trust_env=False, follow_redirects=False
            ) as client,
        ):
            start = time.monotonic()
            target = await destination(row["url"])
            if target is None:
                return "Origin disabled", {}
            url, headers, extensions = target
            async with client.stream(
                "GET", url, headers=headers, extensions=extensions
            ) as response:
                latency = (time.monotonic() - start) * 1000
                outcome = f"HTTP {response.status_code}"
                if not response.is_success or row["kind"] == "http":
                    return outcome, {
                        "latency_ms": latency,
                        "error_rate": float(not response.is_success),
                    }
                body = bytearray()
                async for chunk in response.aiter_raw():
                    body.extend(chunk)
                    if len(body) > 65536:
                        raise ValueError()
                return outcome, parse_metrics(body)
    except (OSError, httpx.HTTPError):
        return "Request failed", {"error_rate": 1.0}
    except (
        httpx.InvalidURL,
        ValueError,
        KeyError,
        TypeError,
        OverflowError,
        RecursionError,
    ):
        return "Invalid metrics", {}


def resources():
    hosts = {
        "java": ("incident-service", ROOT / "services/incident-service"),
        "node": ("frontend", ROOT / "frontend"),
        "mlflow": ("mlflow", ROOT),
    }
    groups = {}
    for proc in psutil.process_iter(["name"]):
        try:
            if proc.info["name"] in hosts:
                name, folder = hosts[proc.info["name"]]
                if Path(proc.cwd()) == folder:
                    for p in [proc, *proc.children(recursive=True)]:
                        p.cpu_percent()
                        groups.setdefault(name, {})[p.pid] = p
        except psutil.Error:
            continue
    result = {}
    try:
        lines = subprocess.check_output(
            [
                "docker",
                "compose",
                "--profile",
                "ai",
                "stats",
                "--no-stream",
                "--format",
                "{{.Name}} {{.CPUPerc}} {{.MemPerc}}",
            ],
            cwd=ROOT,
            timeout=12,
            text=True,
        )
        for line in lines.splitlines():
            container, cpu, mem = line.split()
            name = container.removeprefix("sentinelops-").rsplit("-", 1)[0]
            cores = {"keycloak": 2, "kafka": 1.5, "anomaly-detection": 1}.get(name, 0.5)
            result["postgresql" if name == "postgres" else name] = {
                "cpu": min(1, float(cpu.rstrip("%")) / 100 / cores),
                "memory": min(1, float(mem.rstrip("%")) / 100),
            }
    except (OSError, ValueError, subprocess.SubprocessError):
        logger.warning("Compose stats unavailable")
    for name, processes in groups.items():
        try:
            result[name] = {
                "cpu": min(
                    1,
                    sum(p.cpu_percent() for p in processes.values())
                    / 100
                    / (os.cpu_count() or 1),
                ),
                "memory": min(
                    1, sum(p.memory_percent() for p in processes.values()) / 100
                ),
            }
        except psutil.Error:
            continue
    return result


def fit(matrix):
    split = len(matrix) * 4 // 5
    model = IsolationForest(random_state=42, n_estimators=100, n_jobs=1).fit(
        matrix[:split]
    )
    scores = -model.score_samples(matrix[split:])
    # Refit on the full eligible history so a small retrain includes the newest samples.
    model.fit(matrix)
    return model, min(0.99, max(0.55, float(np.quantile(scores, 0.98)) + 0.001))


def baseline(db, row, cache):
    key = row["tenant_id"], row["source_id"]
    version = row["version"]
    fields = FEATURES[row["kind"]]
    if not version or row["train_requested"]:
        samples = db.execute(
            """SELECT seq,payload FROM endpoint_samples WHERE tenant_id=%s AND source_id=%s
          AND healthy ORDER BY seq DESC LIMIT 1000""",
            key,
        ).fetchall()
        if len(samples) >= 60 and (not version or samples[9]["seq"] > row["last_seq"]):
            matrix = [[s["payload"][f] for f in fields] for s in reversed(samples)]
            model, threshold = fit(matrix)
            version += 1
            with db.transaction():
                db.execute(
                    """INSERT INTO endpoint_models(tenant_id,source_id,version,last_seq,threshold,features,baseline)
                  VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    (
                        *key,
                        version,
                        samples[0]["seq"],
                        threshold,
                        Jsonb(fields),
                        Jsonb(matrix),
                    ),
                )
                db.execute(
                    "UPDATE endpoint_monitors SET version=%s,train_requested=false WHERE tenant_id=%s AND source_id=%s",
                    (version, *key),
                )
            cache[key] = (version, model, threshold)
    if version and (key not in cache or cache[key][0] != version):
        saved = db.execute(
            "SELECT * FROM endpoint_models WHERE tenant_id=%s AND source_id=%s AND version=%s",
            (*key, version),
        ).fetchone()
        cache[key] = (version, fit(saved["baseline"])[0], saved["threshold"])
    return cache.get(key)


def predict(row, metrics, trained):
    fields = FEATURES[row["kind"]]
    problems = [
        label
        for field, (limit, label) in LIMITS.items()
        if metrics.get(field, 0) >= limit
    ]
    score, threshold, version = 0.0, 0.5, "rules-v1"
    if trained and all(f in metrics for f in fields):
        n, model, threshold = trained
        version = f"endpoint-v{n}"
        score = float(-model.score_samples([[metrics[f] for f in fields]])[0])
    if problems:
        score = 1.0
    return dict(
        event_id=str(uuid4()),
        tenant_id=str(row["tenant_id"]),
        source=row["resource_id"],
        observed_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        anomaly=score >= threshold,
        score=score,
        threshold=threshold,
        model_version=version,
        history_size=1,
        mode="active",
        missing_data=not metrics,
        problems=problems,
        **metrics,
    )


async def collect(db, cache, *, standalone=False):
    rows = db.execute("""SELECT m.*,s.resource_id,b.last_seq FROM endpoint_monitors m
      JOIN sources s ON s.tenant_id=m.tenant_id AND s.id=m.source_id
      LEFT JOIN endpoint_models b ON b.tenant_id=m.tenant_id AND b.source_id=m.source_id AND b.version=m.version WHERE m.enabled""").fetchall()
    gate = asyncio.Semaphore(8)
    # Containers monitor registered URLs only. Host process discovery belongs to the host launcher.
    if standalone:
        rows = [row for row in rows if row["kind"] != "resources"]
    stats = None if standalone else asyncio.create_task(asyncio.to_thread(resources))

    async def measure(row):
        if row["kind"] == "resources":
            metrics = (await stats).get(row["resource_id"], {})
            return ("Running" if metrics else "Unavailable"), metrics
        async with gate:
            return await probe(row)

    results = await asyncio.gather(*(measure(row) for row in rows))
    if stats is not None:
        await stats
    for row, (status, metrics) in zip(rows, results):
        try:
            trained = baseline(db, row, cache)
            event = predict(row, metrics, trained)
        except (ValueError, ArithmeticError, RuntimeError):
            logger.exception("Using fallback rules for %s", row["source_id"])
            event = predict(row, metrics, None)
        healthy = (
            not event["anomaly"]
            and not event["missing_data"]
            and (row["kind"] == "json" or metrics.get("error_rate", 0) == 0)
        )
        db.execute(
            """INSERT INTO endpoint_samples(tenant_id,source_id,observed_at,healthy,outcome,payload)
          SELECT tenant_id,source_id,%s,%s,%s,%s FROM endpoint_monitors WHERE tenant_id=%s AND source_id=%s AND enabled""",
            (
                event["observed_at"],
                healthy,
                status,
                Jsonb(event),
                row["tenant_id"],
                row["source_id"],
            ),
        )


async def publish(db):
    pending = db.execute(
        "SELECT * FROM endpoint_samples WHERE NOT published ORDER BY seq LIMIT 300"
    ).fetchall()
    if not pending:
        return
    producer = AIOKafkaProducer(
        bootstrap_servers=os.environ["KAFKA_BOOTSTRAP_SERVERS"], enable_idempotence=True
    )
    try:
        await producer.start()
        for sample in pending:
            await producer.send_and_wait(
                "ai.prediction.v1",
                json.dumps(sample["payload"]).encode(),
                key=f"{sample['tenant_id']}:{sample['source_id']}".encode(),
                headers=[("traceId", str(uuid4()).encode())],
            )
            db.execute(
                "UPDATE endpoint_samples SET published=true WHERE seq=%s",
                (sample["seq"],),
            )
    finally:
        await producer.stop()


async def run(parent):
    cache = {}
    standalone = parent is None
    password_file = os.getenv("INCIDENT_DB_PASSWORD_FILE")
    password = (
        Path(password_file).read_text().strip()
        if password_file
        else os.environ["INCIDENT_DB_PASSWORD"]
    )
    while standalone or os.getppid() == parent:
        start = time.monotonic()
        try:
            host, port = os.environ["INCIDENT_DB_ADDRESS"].rsplit(":", 1)
            with psycopg.connect(
                host=host,
                port=port,
                dbname="sentinelops",
                user="incident_app",
                password=password,
                connect_timeout=4,
                options="-c search_path=incident",
                row_factory=dict_row,
                autocommit=True,
            ) as db:
                if db.execute(
                    "SELECT to_regclass('endpoint_monitors') IS NOT NULL AS ready, pg_try_advisory_lock(7453198) AS leader"
                ).fetchone() == {"ready": True, "leader": True}:
                    await collect(db, cache, standalone=standalone)
                    async with asyncio.timeout(15):
                        await publish(db)
                    if standalone:
                        Path("/tmp/heartbeat").touch()
        except Exception:
            logger.exception("Monitor cycle failed, retrying")
        while (standalone or os.getppid() == parent) and time.monotonic() - start < 30:
            await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(run(None if sys.argv[1] == "--standalone" else int(sys.argv[1])))
