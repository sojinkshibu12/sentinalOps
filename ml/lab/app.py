"""Bounded experiment target. Only run through collect.py on its private socket."""

import asyncio
import sqlite3
import time
from typing import Literal

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
latency = Histogram("lab_http_duration_seconds", "Request duration", ["status"])
queries = Counter("lab_queries", "Completed SQLite queries")
database = sqlite3.connect(":memory:")
database.execute("CREATE TABLE orders (amount INTEGER)")
database.executemany("INSERT INTO orders VALUES (?)", ((n,) for n in range(750)))
pressure: bytearray | None = None
sequence = 0


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/work/{mode}")
async def work(
    mode: Literal["normal", "cpu", "memory", "slow_db", "http_errors"],
) -> Response:
    global pressure, sequence
    started = time.perf_counter()
    sequence += 1
    if mode != "memory":
        pressure = None
    elif pressure is None:
        pressure = bytearray(48 * 1024 * 1024)
    if mode == "cpu":
        stop = time.perf_counter() + 0.035
        while time.perf_counter() < stop:
            sum(i * i for i in range(1000))
    if mode == "slow_db":
        database.execute(
            "SELECT sum(a.amount * b.amount) FROM orders a CROSS JOIN orders b"
        ).fetchone()
    else:
        database.execute("SELECT amount FROM orders WHERE rowid = 1").fetchone()
    queries.inc()
    await asyncio.sleep(0.002)
    status = 503 if mode == "http_errors" and sequence % 2 == 0 else 200
    latency.labels(str(status)).observe(time.perf_counter() - started)
    return Response(status_code=status)
