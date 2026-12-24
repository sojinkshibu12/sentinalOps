"""Gradual, local-only customer simulation with one cart per visitor."""

import asyncio
import json
import random
import time
from collections import Counter
from datetime import UTC, datetime

import psutil
from httpx import HTTPError

# Ten increasingly busy arrival windows. The smaller profile preserves the original run.
GROUPS = {1000: (100,) * 10, 5000: (100, 200, 300, 400, 500, 600, 650, 700, 750, 800)}
LIMITS = {1000: (32, 16), 5000: (240, 24)}


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def save(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n")
    temporary.replace(path)


class Traffic:
    def __init__(self, client, users=1000):
        self.client = client
        self.busy = users == 5000
        self.rate, concurrency = LIMITS[users]
        self.slots = asyncio.Semaphore(concurrency)
        self.pacer = asyncio.Lock()
        self.next_request = 0
        self.ready = asyncio.Event()
        self.ready.set()
        self.inflight = 0
        self.shopping = 0
        self.current = Counter()

    async def request(self, user, path, cart=None):
        async with self.slots:
            async with self.pacer:
                await self.ready.wait()
                await asyncio.sleep(max(0, self.next_request - time.monotonic()))
                self.next_request = time.monotonic() + 1 / self.rate
            stats = self.current
            stats["requests"] += 1
            self.inflight += 1
            try:
                header = {"X-Demo-Visitor": str(user)}
                if cart is None:
                    response = await self.client.get(path, headers=header)
                else:
                    response = await self.client.post(
                        path, json={"items": cart}, headers=header
                    )
                response.raise_for_status()
                return response.json() if path != "/" else True
            except HTTPError:
                stats["failed_requests"] += 1
                return None
            finally:
                self.inflight -= 1


async def visitor(traffic, user, seed, delay, finish):
    rng = random.Random(seed + user)
    await asyncio.sleep(delay)
    traffic.current["visits"] += 1
    traffic.shopping += 1
    try:
        if rng.random() < 0.65:
            traffic.current["home_views"] += 1
            if not await traffic.request(user, "/"):
                return
            await asyncio.sleep(rng.uniform(0.1, 0.6))
        products = await traffic.request(user, "/api/products")
        if not products:
            return
        await asyncio.sleep(rng.uniform(0.3, 1.8))
        behavior = rng.random()
        if behavior < 0.20:
            traffic.current["browse_only"] += 1
            return
        comparisons = rng.randint(2, 4) if traffic.busy else int(rng.random() < 0.4)
        for _ in range(comparisons):
            if traffic.busy:
                await asyncio.sleep(rng.uniform(0.2, 0.8))
            traffic.current["comparisons"] += 1
            products = await traffic.request(user, "/api/products")
            if not products:
                return
        if behavior < 0.43:
            traffic.current["browse_only"] += 1
        else:
            picks = rng.sample(products, rng.choice([1, 1, 2, 3]))
            cart = {p["id"]: rng.choice([1, 1, 2]) for p in picks}
            traffic.current["carts"] += 1
            await asyncio.sleep(rng.uniform(0.4, 2))
            if rng.random() < 0.45:
                cart[picks[0]["id"]] += 1
                traffic.current["quantity_changes"] += 1
            if len(cart) > 1 and rng.random() < 0.35:
                del cart[picks[-1]["id"]]
                traffic.current["removals"] += 1
            if traffic.busy:
                traffic.current["price_checks"] += 1
                prices = await traffic.request(user, "/api/products")
                if not prices:
                    traffic.current["unfinished"] += 1
                    return
                if any(
                    p["price"]
                    != next(item["price"] for item in prices if item["id"] == p["id"])
                    for p in picks
                ):
                    traffic.current["abandoned"] += 1
                    return
            if behavior < 0.78:
                traffic.current["abandoned"] += 1
                return
            order = await traffic.request(user, "/api/checkout", cart)
            if order is None:
                traffic.current["failed_checkouts"] += 1
                return
            if order["total"] != sum(
                cart.get(p["id"], 0) * p["price"] for p in products
            ):
                raise ValueError("Unexpected order total")
            traffic.current.update(
                orders=1, units=sum(cart.values()), sales_cents=order["total"]
            )
    finally:
        traffic.shopping -= 1
    # Some customers linger after browsing or purchasing and return to the catalog.
    while time.monotonic() < finish:
        wait = rng.uniform(12, 28) if traffic.busy else rng.uniform(25, 65)
        if time.monotonic() + wait >= finish:
            break
        await asyncio.sleep(wait)
        traffic.current["return_views"] += 1
        await traffic.request(user, "/api/products")


def snapshot(report, traffic):
    total = Counter()
    for phase in report["phases"]:
        total.update(phase["counts"])
    return {
        **report,
        "updated": now(),
        "totals": dict(total),
        "shopping": traffic.shopping,
        "inflight": traffic.inflight,
        "paused": not traffic.ready.is_set(),
    }


async def monitor(client, traffic, report, path, done):
    psutil.cpu_percent()
    pressure = 0
    while not done.is_set():
        cpu = psutil.cpu_percent()
        memory = psutil.virtual_memory().available
        if cpu >= 85 or memory < 2 * 1024**3:
            pressure += 1
        else:
            pressure = 0
        if pressure >= 3:
            traffic.ready.clear()
        elif not pressure:
            traffic.ready.set()
        if pressure >= 30:
            raise RuntimeError("Stopped after sustained CPU or memory pressure")
        try:
            metrics = (await client.get("/metrics.json")).raise_for_status().json()
            report.setdefault("baseline", metrics)
            peaks = report.setdefault("peak", {})
            for key in (
                "cpu",
                "memory",
                "requests_per_second",
                "latency_ms",
                "error_rate",
            ):
                peaks[key] = max(peaks.get(key, 0), metrics[key])
            report["metrics"] = metrics
            report["peak_shop_rss_mb"] = round(
                peaks["memory"] * psutil.virtual_memory().total / 1024**2, 2
            )
            report["baseline_shop_rss_mb"] = round(
                report["baseline"]["memory"] * psutil.virtual_memory().total / 1024**2,
                2,
            )
            report["metrics_at"] = now()
        except HTTPError:
            report.pop("metrics", None)
        report["min_available_mb"] = min(
            report.get("min_available_mb", memory // 1024**2), memory // 1024**2
        )
        report["peak_host_cpu"] = max(cpu, report.get("peak_host_cpu", 0))
        report["host_cpu"] = cpu
        report["available_mb"] = memory // 1024**2
        save(path, snapshot(report, traffic))
        try:
            await asyncio.wait_for(done.wait(), timeout=1)
        except TimeoutError:
            pass


async def ramp(client, seconds, seed, path, users=1000):
    traffic = Traffic(client, users)
    groups = GROUPS[users]
    done = asyncio.Event()
    report = {
        "mode": "ramp",
        "started": now(),
        "seed": seed,
        "target": users,
        "request_limit": traffic.rate,
        "phases": [],
        "status": "running",
    }
    step = seconds / len(groups)
    start = time.monotonic()
    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(monitor(client, traffic, report, path, done))
            async with asyncio.TaskGroup() as shoppers:
                count = 0
                for index, size in enumerate(groups):
                    traffic.current = Counter()
                    count += size
                    report["phases"].append(
                        {
                            "name": f"{count} users",
                            "start": now(),
                            "counts": traffic.current,
                        }
                    )
                    print(
                        f"{now()}  Group {index + 1}/10 · growing to {count} unique visitors"
                    )
                    for offset in range(size):
                        shoppers.create_task(
                            visitor(
                                traffic,
                                count - size + offset + 1,
                                seed,
                                step * offset / size,
                                start + seconds,
                            )
                        )
                    await asyncio.sleep(step)
            done.set()
        report["status"] = "complete"
    finally:
        report["ended"] = now()
        if report["status"] != "complete":
            report["status"] = "stopped"
        save(path, snapshot(report, traffic))
    return snapshot(report, traffic)
