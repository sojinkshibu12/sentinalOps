"""Loopback-only demo store. No accounts, payment processing or external requests."""

import asyncio
import math
import os
import time
from collections import deque
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Literal
from uuid import uuid4

import httpx
import psutil
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StrictInt
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).parent
PRODUCTS = [
    {
        "id": "ridge",
        "name": "First Light",
        "origin": "Ethiopia",
        "notes": "Peach · Jasmine · Honey",
        "roast": "Light",
        "price": 1800,
    },
    {
        "id": "sun",
        "name": "Daybreak",
        "origin": "Colombia",
        "notes": "Caramel · Orange · Almond",
        "roast": "Medium",
        "price": 1600,
    },
    {
        "id": "moon",
        "name": "After Hours",
        "origin": "Brazil",
        "notes": "Cocoa · Hazelnut · Fig",
        "roast": "Dark",
        "price": 1700,
    },
]
PRICES = {p["id"]: p["price"] for p in PRODUCTS}
WINDOW = 30
samples = deque(maxlen=10000)
process = psutil.Process()
fault = "normal"
expires = 0.0


def scenario():
    return fault if time.monotonic() < expires else "normal"


async def visitors(app):
    # A single in-process shopper exercises the actual API without network traffic.
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        while True:
            await client.get("/api/products")
            await asyncio.sleep(1)


@asynccontextmanager
async def lifespan(app):
    process.cpu_percent()
    worker = asyncio.create_task(visitors(app))
    try:
        yield
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver", os.getenv("SHOP_HOST", "localhost")]
)


@app.middleware("http")
async def measure(request, call_next):
    if request.url.path not in ("/api/products", "/api/checkout"):
        return await call_next(request)
    started = time.monotonic()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        now = time.monotonic()
        samples.append((now, (now - started) * 1000, status >= 500))


@app.get("/")
def home():
    return FileResponse(ROOT / "index.html")


@app.get("/health")
async def health():
    if scenario() == "outage":
        raise HTTPException(503, "Store unavailable")
    return {"status": "up"}


@app.get("/metrics.json")
async def metrics():
    now = time.monotonic()
    recent = [point for point in samples.copy() if now - point[0] < WINDOW]
    if not recent:
        raise HTTPException(503, "Waiting for the first request")
    latencies = sorted(point[1] for point in recent)
    return {
        "cpu": min(1, process.cpu_percent() / 100 / (os.cpu_count() or 1)),
        "memory": min(1, process.memory_percent() / 100),
        "latency_ms": latencies[math.ceil(0.95 * len(recent)) - 1],
        "error_rate": sum(point[2] for point in recent) / len(recent),
        "requests_per_second": len(recent) / WINDOW,
        "scenario": scenario(),
        "remaining": max(0, math.ceil(expires - now)),
    }


class Scenario(BaseModel):
    name: Literal["normal", "slow", "outage"]


@app.post("/scenario")
async def change(setting: Scenario):
    global fault, expires
    fault = setting.name
    expires = time.monotonic() + (120 if fault != "normal" else 0)
    return {"scenario": scenario()}


async def simulate():
    if scenario() == "outage":
        raise HTTPException(503, "Store unavailable. Your cart is saved.")
    if scenario() == "slow":
        await asyncio.sleep(1.4)


@app.get("/api/products")
async def products():
    await simulate()
    return PRODUCTS


class Order(BaseModel):
    items: dict[str, StrictInt] = Field(min_length=1, max_length=len(PRODUCTS))


@app.post("/api/checkout")
async def checkout(order: Order):
    await simulate()
    if any(key not in PRICES or not 1 <= qty <= 10 for key, qty in order.items.items()):
        raise HTTPException(422, "Invalid product or quantity")
    return {
        "order": uuid4().hex[:8].upper(),
        "total": sum(PRICES[k] * n for k, n in order.items.items()),
    }
