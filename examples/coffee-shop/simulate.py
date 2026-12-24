"""Bounded shopping sessions against the local Fieldwork Coffee demo only."""

import argparse
import asyncio
import fcntl
import random
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx
from ramp import GROUPS, ramp, save

STORE = "http://127.0.0.1:3105"
REPORT = Path(__file__).resolve().parents[2] / "reports" / "coffee-shop"


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def plan(mode, seconds):
    quarter = seconds // 4
    if mode == "normal":
        return [("Shopping", seconds, 2, "normal")]
    if mode == "incident":
        return [
            ("Shopping", quarter, 2, "normal"),
            ("Slow store", min(105, seconds // 2), 6, "slow"),
            ("Recovery", seconds - quarter - min(105, seconds // 2), 2, "normal"),
        ]
    return [
        ("Shopping", quarter, 1, "normal"),
        ("Sale rush", seconds - 2 * quarter, 7, "normal"),
        ("Recovery", quarter, 1, "normal"),
    ]


async def shop(client, rng, counts, deadline):
    async def pause(low, high):
        await asyncio.sleep(
            min(rng.uniform(low, high), max(0, deadline - time.monotonic()))
        )
        return time.monotonic() < deadline

    async def request(method, path, **kwargs):
        counts["requests"] += 1
        try:
            result = await client.request(method, path, **kwargs)
            result.raise_for_status()
            return result.json()
        except httpx.HTTPError:
            counts["failed_requests"] += 1
            return None

    while await pause(0.4, 1.8):
        counts["visits"] += 1
        products = await request("GET", "/api/products")
        if not products:
            continue
        # Some visitors revisit the catalog before deciding.
        if (
            rng.random() < 0.4
            and await pause(0.4, 1.5)
            and not await request("GET", "/api/products")
        ):
            continue
        if rng.random() < 0.50:
            counts["browse_only"] += 1
            continue
        chosen = rng.sample(products, rng.choice([1, 1, 1, 2, 3]))
        cart = {p["id"]: rng.choice([1, 1, 1, 2]) for p in chosen}
        counts["carts"] += 1
        if not await pause(0.6, 2.5):
            counts["unfinished"] += 1
            break
        if rng.random() < 0.55:
            counts["abandoned"] += 1
            continue
        order = await request("POST", "/api/checkout", json={"items": cart})
        if order:
            expected = sum(p["price"] * cart[p["id"]] for p in chosen)
            if order["total"] != expected:
                raise ValueError("Unexpected checkout total")
            counts["orders"] += 1
            counts["units"] += sum(cart.values())
            counts["sales_cents"] += order["total"]
        else:
            counts["failed_checkouts"] += 1


async def set_mode(client, name):
    response = await client.post("/scenario", json={"name": name})
    response.raise_for_status()


async def publish_phase(client, report, phase, totals, path):
    while True:
        try:
            report["metrics"] = (
                (await client.get("/metrics.json")).raise_for_status().json()
            )
        except httpx.HTTPError:
            report.pop("metrics", None)
        save(
            path,
            {
                **report,
                "status": "running",
                "updated": now(),
                "phases": [*report["phases"], phase],
                "totals": dict(totals + phase["counts"]),
            },
        )
        await asyncio.sleep(1)


async def run(client, mode, seconds, seed, path=None):
    home = await client.get("/")
    if "<title>Fieldwork Coffee" not in home.text:
        raise ValueError("Port 3105 is not serving Fieldwork Coffee")
    initial = (await client.get("/metrics.json")).raise_for_status().json()
    if initial["scenario"] != "normal":
        raise ValueError("Return the store to Normal before starting.")
    report = {
        "started": now(),
        "mode": mode,
        "seed": seed,
        "baseline": initial,
        "phases": [],
    }
    totals = Counter()
    for index, (name, duration, workers, setting) in enumerate(plan(mode, seconds)):
        start = now()
        print(f"{start}  {name} · {workers} shopper sessions at a time · {duration}s")
        counts = Counter()
        phase = {"name": name, "start": start, "counts": counts}
        live = (
            asyncio.create_task(publish_phase(client, report, phase, totals, path))
            if path
            else None
        )
        try:
            if setting != "normal":
                await set_mode(client, setting)
            deadline = time.monotonic() + duration
            async with asyncio.TaskGroup() as group:
                for worker in range(workers):
                    group.create_task(
                        shop(
                            client,
                            random.Random(seed + 100 * index + worker),
                            counts,
                            deadline,
                        )
                    )
            reading = (await client.get("/metrics.json")).raise_for_status().json()
        finally:
            if live:
                live.cancel()
                await asyncio.gather(live, return_exceptions=True)
            if setting != "normal":
                await set_mode(client, "normal")
        report["phases"].append(
            {
                "name": name,
                "start": start,
                "end": now(),
                "counts": dict(counts),
                "last_30s": reading,
            }
        )
        totals.update(counts)
        print(
            f"  {counts['visits']} visits · {counts['orders']} orders · {reading['requests_per_second']:.2f} req/s · p95 {reading['latency_ms']:.1f} ms · {reading['error_rate']:.1%} errors"
        )
    report.update(ended=now(), totals=dict(totals), status="complete")
    if path:
        save(path, report)
    return report


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=["ramp", "rush", "normal", "incident"], default="ramp"
    )
    parser.add_argument("--seconds", type=int, default=180)
    parser.add_argument(
        "--users",
        type=int,
        choices=sorted(GROUPS),
        help="Ramp profile (default 5000 visitors)",
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.users and args.mode != "ramp":
        parser.error("--users applies only to ramp mode")
    minimum = {"ramp": 120, "incident": 160}.get(args.mode, 30)
    if not minimum <= args.seconds <= 3600:
        parser.error(f"Choose {minimum}–3600 seconds for this mode")
    REPORT.mkdir(parents=True, exist_ok=True)
    with (REPORT / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("A shopping simulation is already running")
        async with httpx.AsyncClient(
            base_url=STORE, timeout=5, trust_env=False, follow_redirects=False
        ) as client:
            if args.mode == "ramp":
                if "<title>Fieldwork Coffee" not in (await client.get("/")).text:
                    raise ValueError("Expected Fieldwork Coffee on port 3105")
                if (await client.get("/metrics.json")).raise_for_status().json()[
                    "scenario"
                ] != "normal":
                    raise ValueError("Return the shop to Normal first")
                report = await ramp(
                    client,
                    args.seconds,
                    args.seed,
                    REPORT / "live.json",
                    args.users or 5000,
                )
            else:
                report = await run(
                    client, args.mode, args.seconds, args.seed, REPORT / "live.json"
                )
            path = REPORT / (report["started"].replace(":", "-") + ".json")
            save(path, report)
    totals = Counter(report["totals"])
    print(
        f"{totals['visits']} visits · {totals['abandoned']} abandoned carts · {totals['orders']} demo orders · ${totals['sales_cents'] / 100:.2f} simulated sales · {totals['failed_requests']} failed requests"
    )
    if "peak" in report:
        peak = report["peak"]
        print(
            f"Shop peaks · {peak['requests_per_second']:.2f} req/s · CPU {peak['cpu']:.2%} · RAM {peak['memory']:.3%}"
        )
    print(f"Report saved to {path}")
    print(
        "SentinelOps → Services → Fieldwork Coffee. Allow one 30s collection cycle for the latest metrics."
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except httpx.ConnectError:
        raise SystemExit("Start ./scripts/run-shop.sh first.") from None
    except (httpx.HTTPError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
